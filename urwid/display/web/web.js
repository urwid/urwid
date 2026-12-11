// Urwid web (CGI/Asynchronous Javascript) display module
//    Copyright (C) 2004-2005  Ian Ward
//
//    This library is free software; you can redistribute it and/or
//    modify it under the terms of the GNU Lesser General Public
//    License as published by the Free Software Foundation; either
//    version 2.1 of the License, or (at your option) any later version.
//
//    This library is distributed in the hope that it will be useful,
//    but WITHOUT ANY WARRANTY; without even the implied warranty of
//    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
//    Lesser General Public License for more details.
//
//    You should have received a copy of the GNU Lesser General Public
//    License along with this library; if not, write to the Free Software
//    Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA
//
// Urwid web site: https://urwid.org/

// The CGI transport of the page script. The CGI screen sends it after _browser/common.js, which it uses.

// Boundary used by the multipart/x-mixed-replace stream the CGI screen sends.
const boundary = "ZZ";

const check_font_delay = 1000;
const poll_again_delay = 500;
const send_queue_max = 32;
// The largest request body: the least write to a pipe POSIX keeps whole, so the server writes the keys at once.
const send_body_max = 512;
// Waits before sending keys a full pipe refused again: doubled on each refusal in a row, up to the server's Retry-After.
const send_again_delay_min = 100;
const send_again_delay_max = 1000;

const request_url = document.URL;

let update_method = null;
let urwid_id = null;
let screen_x = null;
let screen_y = null;

let send_queue = [];
let sending = false;

function load_web_display() {
    if (typeof fetch !== "function") {
        set_status("Connection Failed");
        alert("This browser is too old to run the urwid web display.");
        return;
    }

    document.addEventListener("keydown", body_keydown);
    window.addEventListener("resize", body_resize);

    update_method = supports_streaming() ? "multipart" : "polling";

    body_resize();
    send_queue = []; // don't queue the first resize, it is sent with the request

    set_status("Connecting");
    void start_connection();

    setInterval(body_resize, check_font_delay);
}

// The multipart update method needs the response body as a stream: browsers
// only demultiplex multipart/x-mixed-replace for images and navigations.
function supports_streaming() {
    return typeof ReadableStream === "function"
        && typeof TextDecoder === "function"
        && typeof Response === "function"
        && "body" in Response.prototype;
}

async function start_connection() {
    try {
        const response = await fetch(request_url, {
            method: "POST",
            headers: {
                "X-Urwid-Method": update_method,
                "Content-Type": "text/plain; charset=utf-8"
            },
            body: "window resize " + screen_x + " " + screen_y + "\n"
        });
        if (!check_response(response)) {
            return;
        }

        urwid_id = response.headers.get("X-Urwid-ID");
        set_status(update_method === "polling" ? "Polling" : "Connected");
        void flush_send_queue();

        if (update_method === "polling") {
            if (handle_update(await response.text())) {
                poll_again();
            }
        } else {
            await read_updates(response.body);
        }
    } catch (e) {
        connection_failed(e);
    }
}

async function do_poll() {
    if (update_method !== "polling" || urwid_id === null) {
        return;
    }
    try {
        const response = await fetch(request_url, {
            method: "POST",
            headers: {
                "X-Urwid-Method": "polling",
                "X-Urwid-ID": urwid_id,
                "Content-Type": "text/plain; charset=utf-8"
            },
            body: ""
        });
        if (!check_response(response)) {
            return;
        }
        if (handle_update(await response.text())) {
            poll_again();
        }
    } catch (e) {
        connection_failed(e);
    }
}

function poll_again() {
    if (update_method === "polling") {
        setTimeout(do_poll, poll_again_delay);
    }
}

// Read screen updates from the multipart/x-mixed-replace body stream.
async function read_updates(body) {
    const reader = body.getReader();
    const decoder = new TextDecoder("utf-8");
    const parser = new MultipartParser(boundary);

    try {
        for (;;) {
            const chunk = await reader.read();
            if (chunk.done) {
                break;
            }
            let open = true;
            for (const part of parser.push(decoder.decode(chunk.value, {stream: true}))) {
                open = handle_update(part);
                if (!open) {
                    break;
                }
            }
            if (!open || parser.finished) {
                return;
            }
        }
        set_status("Connection Closed");
        update_method = null;
    } finally {
        await reader.cancel();
    }
}

// Split a multipart/x-mixed-replace body into the payload of each part.
class MultipartParser {
    constructor(boundary_id) {
        this.delimiter = "\r\n--" + boundary_id;
        this.buffer = "";
        this.preamble = true;
        this.finished = false;
    }

    push(text) {
        this.buffer += text;

        const parts = [];
        while (!this.finished) {
            const index = this.buffer.indexOf(this.delimiter);
            if (index < 0) {
                break;
            }
            // "--" marks the closing delimiter, "\r\n" ends the boundary line.
            const tail = index + this.delimiter.length;
            if (this.buffer.length < tail + 2) {
                break;
            }

            const part = this.buffer.slice(0, index);
            this.finished = this.buffer.startsWith("--", tail);
            this.buffer = this.buffer.slice(tail + 2);

            if (this.preamble) {
                this.preamble = false;
            } else {
                // an empty header block separates the part headers from the payload
                parts.push(part.startsWith("\r\n") ? part.slice(2) : part);
            }
        }
        return parts;
    }
}

// Returns false once the server has closed the connection.
function handle_update(payload) {
    let text = payload;
    if (text.startsWith("\r\n")) {
        text = text.slice(2); // padding after the CGI headers
    }
    if (text.endsWith("\n")) {
        text = text.slice(0, -1); // terminator of the last row
    }

    if (text === "") {
        return true; // keepalive
    }
    if (text === "Z") {
        set_status("Connection Closed");
        update_method = null;
        return false;
    }

    render_update(text);
    return true;
}

function connection_failed(reason) {
    if (!update_method) {
        return; // the connection was closed on purpose
    }
    set_status("Connection Failed");
    alert("Error talking to server: " + reason);
}

// Returns false if the response was an error that has been reported already.
function check_response(response) {
    if (response.ok) {
        return true;
    }
    if (response.status === 404 && urwid_id !== null) {
        set_status("Connection Closed");
        update_method = null;
        return false;
    }
    if (response.status === 403 && update_method === "polling") {
        set_status("Server Refused Connection");
        alert("This server does not allow polling clients.\n\n" +
            "Please use a web browser that can read streaming " +
            "responses, such as Mozilla Firefox");
        return false;
    }
    if (response.status === 503) {
        set_status("Connection Failed");
        alert("The server has reached its maximum number of " +
            "connections.\n\nPlease try again later.");
        return false;
    }
    set_status("Connection Failed");
    alert("Error from server: " + response.statusText);
    return false;
}

function body_keydown(e) {
    if (!update_method) {
        return;
    }

    const name = key_event_name(e);
    if (name === null) {
        return;
    }

    e.stopPropagation();
    e.preventDefault();

    send_key(name);
}

function send_key(key) {
    if (send_queue.length >= send_queue_max) {
        return; // buffer overrun
    }
    send_queue.push(key);
    void flush_send_queue();
}

async function flush_send_queue() {
    if (sending || urwid_id === null || !update_method) {
        return;
    }

    sending = true;
    try {
        const encoder = new TextEncoder();
        let send_again_delay = send_again_delay_min;
        while (send_queue.length > 0 && update_method) {
            // the first key is always sent; each key ends with a line feed
            let count = 1;
            let size = encoder.encode(send_queue[0] + "\n").length;
            while (count < send_queue.length) {
                const next = encoder.encode(send_queue[count] + "\n").length;
                if (size + next > send_body_max) {
                    break;
                }
                size += next;
                count += 1;
            }
            const keys = send_queue.splice(0, count);

            const response = await fetch(request_url, {
                method: "POST",
                headers: {
                    "X-Urwid-ID": urwid_id,
                    "Content-Type": "text/plain; charset=utf-8"
                },
                body: keys.join("\n") + "\n"
            });
            if (response.status === 429) {
                // the application reads no input now: send the same keys again, ahead of the newer ones
                send_queue = keys.concat(send_queue);
                await new Promise((resolve) => setTimeout(resolve, send_again_delay));
                send_again_delay = Math.min(send_again_delay * 2, send_again_delay_max);
                continue;
            }
            if (!check_response(response)) {
                return;
            }
            send_again_delay = send_again_delay_min;
        }
    } catch (e) {
        connection_failed(e);
    } finally {
        sending = false;
    }
}

function body_resize() {
    // the measured size is a quotient of floats, and the server takes whole numbers only
    const [x_size, y_size] = measure_screen().map(Math.floor);
    if (screen_x !== x_size || screen_y !== y_size) {
        send_key("window resize " + x_size + " " + y_size);
    }
    screen_x = x_size;
    screen_y = y_size;
}
