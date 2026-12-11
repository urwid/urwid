// Urwid WebSocket display: the page script's connection to urwid.display.websocket.Screen

// Loaded after web_common.js, whose rendering and key names it uses.
// A message from the server is a screen update in the row format of render_update(),
// or a JSON object, which starts with "{" where a row never does:
// {"type": "title", "title": <text or null>}, {"type": "bell"}, {"type": "notify", "title": <text>, "body": <text>},
// {"type": "clipboard", "text": <text>} and {"type": "progress", "state": <name or null>, "percent": <n>}.
// The page sends JSON messages: {"type": "key", "key": <name>}, {"type": "resize", "cols": <n>, "rows": <n>},
// {"type": "cell size", "width": <n>, "height": <n>},
// {"type": "mouse", "event": <name>, "button": <n>, "col": <n>, "row": <n>, "x": <n>, "y": <n>},
// {"type": "focus", "focused": <bool>} and {"type": "color scheme", "scheme": "dark" or "light"}.

"use strict";

const check_font_delay = 1000;

let socket = null;
// the title the page was served with, shown again when the server asks for none
let page_title = null;
const dark_scheme = window.matchMedia("(prefers-color-scheme: dark)");
let screen_x = null;
let screen_y = null;
// the cell size last sent, in whole pixels
let cell_width = null;
let cell_height = null;
// a notification that waits for the user's permission, which the page asks for at the next key press or click
let pending_notification = null;

// urwid's button numbers for MouseEvent.button: left, middle, right, back, forward
const mouse_buttons = [1, 2, 3, 8, 9];
// the MouseEvent.buttons bit of each MouseEvent.button value
const button_bits = [1, 4, 2, 8, 16];
// the urwid number of the button held down, which drag and release events report, or null
let pressed_button = null;
// the MouseEvent.buttons bit of that button, and the pointer that pressed it
let pressed_bit = 0;
let pressed_pointer = null;
// the cell of the last press or drag, so a drag is sent only when the pointer reaches another cell
let last_cell = null;

// the wheel distance of one step, in lines of text; one notch of a mouse wheel is about this or more
const wheel_lines = 3;
// the wheel distance not sent yet, so the small steps of a touchpad add up to whole steps
let wheel_x = 0;
let wheel_y = 0;

function websocket_url() {
    const url = new URL(document.body.dataset.websocketPath, window.location.href);
    url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
    return url;
}

function send_message(message) {
    if (socket !== null && socket.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify(message));
    }
}

function on_keydown(e) {
    if (socket === null) {
        return;
    }
    const name = key_event_name(e);
    if (name === null) {
        return;
    }
    e.stopPropagation();
    e.preventDefault();
    send_message({type: "key", key: name});
}

// The modifier prefix of a mouse event name, in the order urwid writes it.
function mouse_modifiers(e) {
    let mod = "";
    if (e.shiftKey) { mod += "shift "; }
    if (e.altKey || e.metaKey) { mod += "meta "; }
    if (e.ctrlKey) { mod += "ctrl "; }
    return mod;
}

// The position of the pointer from the top left corner of the screen, as [x, y] in pixels.
function mouse_point(e) {
    const text = document.getElementById('text');
    const rect = text.getBoundingClientRect();
    // the rows start inside the border of the text area
    return [e.clientX - rect.left - text.clientLeft, e.clientY - rect.top - text.clientTop];
}

// The screen cell under the pointer, as [column, row]; it may be outside the screen.
function mouse_cell(e) {
    const [char_width, char_height] = char_size();
    const [x, y] = mouse_point(e);
    return [Math.floor(x / char_width), Math.floor(y / char_height)];
}

function inside_screen(cell) {
    return screen_x !== null && cell[0] >= 0 && cell[1] >= 0 && cell[0] < screen_x && cell[1] < screen_y;
}

// The nearest cell of the screen, for a drag or a release outside it.
function clamp_cell(cell) {
    return [Math.min(Math.max(cell[0], 0), screen_x - 1), Math.min(Math.max(cell[1], 0), screen_y - 1)];
}

// The pixels from the left and the top edge of cell to the pointer, within the cell as the server knows its size.
function cell_offset(e, cell) {
    const [char_width, char_height] = char_size();
    const [x, y] = mouse_point(e);
    const inside = (value, size) => Math.min(Math.max(Math.floor(value), 0), Math.max(Math.round(size), 1) - 1);
    return [inside(x - cell[0] * char_width, char_width), inside(y - cell[1] * char_height, char_height)];
}

function send_mouse(event, e, button, cell) {
    const [x, y] = cell_offset(e, cell);
    send_message({
        type: "mouse", event: mouse_modifiers(e) + event, button: button, col: cell[0], row: cell[1], x: x, y: y,
    });
}

function on_pointerdown(e) {
    const button = mouse_buttons[e.button];
    const cell = mouse_cell(e);
    // a second button pressed while one is held is not reported
    if (socket === null || button === undefined || pressed_button !== null || !inside_screen(cell)) {
        return;
    }
    e.preventDefault();
    // the release arrives here even when the pointer leaves the screen first
    e.currentTarget.setPointerCapture(e.pointerId);
    pressed_button = button;
    pressed_bit = button_bits[e.button];
    pressed_pointer = e.pointerId;
    last_cell = cell;
    send_mouse("mouse press", e, button, cell);
}

function release(e, cell) {
    send_mouse("mouse release", e, pressed_button, cell);
    pressed_button = null;
    pressed_pointer = null;
}

// With several buttons held, the browser reports each one released before the last as a pointermove,
// and only the last one as a pointerup, so both check whether the pressed button is still held.
function on_pointermove(e) {
    if (pressed_button === null || e.pointerId !== pressed_pointer) {
        return;
    }
    const cell = clamp_cell(mouse_cell(e));
    if ((e.buttons & pressed_bit) === 0) {
        release(e, cell);
        return;
    }
    if (cell[0] === last_cell[0] && cell[1] === last_cell[1]) {
        return;
    }
    last_cell = cell;
    send_mouse("mouse drag", e, pressed_button, cell);
}

function on_pointerup(e) {
    if (pressed_button === null || e.pointerId !== pressed_pointer || (e.buttons & pressed_bit) !== 0) {
        return;
    }
    e.preventDefault();
    release(e, clamp_cell(mouse_cell(e)));
}

// The browser took the pointer away, for example for a touch gesture, without a pointerup;
// the application still gets the release.
function on_pointercancel(e) {
    if (pressed_button === null || e.pointerId !== pressed_pointer) {
        return;
    }
    release(e, last_cell);
}

// Add a wheel distance to the one not sent yet, and return the remainder and the direction of a step,
// -1, 0 or 1. A large distance, such as a mouse notch, is one step, as a terminal reports one notch.
function wheel_step(pending, delta, step) {
    // a turn the other way drops the distance left from the last one
    const total = Math.sign(pending) === -Math.sign(delta) ? delta : pending + delta;
    if (Math.abs(total) < step) {
        return [total, 0];
    }
    return [total % step, Math.sign(total)];
}

function on_wheel(e) {
    const cell = mouse_cell(e);
    // the wheel turned with ctrl held is left to the browser, which zooms the page with it
    if (socket === null || e.ctrlKey || !inside_screen(cell)) {
        return;
    }
    e.preventDefault();
    const line = char_size()[1];
    // WheelEvent.deltaMode: 0 is pixels, 1 is lines, 2 is pages
    const scale = [1, line, line * screen_y][e.deltaMode] || 1;
    let up_down;
    let left_right;
    [wheel_y, up_down] = wheel_step(wheel_y, e.deltaY * scale, wheel_lines * line);
    [wheel_x, left_right] = wheel_step(wheel_x, e.deltaX * scale, wheel_lines * line);
    if (up_down !== 0) {
        send_mouse("mouse press", e, up_down < 0 ? 4 : 5, cell);
    }
    if (left_right !== 0) {
        send_mouse("mouse press", e, left_right < 0 ? 6 : 7, cell);
    }
}

// force sends the size even when it did not change, for the server's first view of it
function on_resize(force) {
    // the screen uses at most this size, so the text area is not wider or taller and takes no mouse input beyond it;
    // a page without the attributes, such as one an adapter writes itself, has no limit
    const limits = document.body.dataset;
    const max_cols = Number(limits.maxCols) || Infinity;
    const max_rows = Number(limits.maxRows) || Infinity;
    // the measured size is a quotient of floats, and not a number before the fonts are laid out
    const [x_size, y_size] = measure_screen(max_cols, max_rows).map(Math.floor);
    if (!(x_size >= 1 && y_size >= 1)) {
        return;
    }
    if (force === true || screen_x !== x_size || screen_y !== y_size) {
        send_message({type: "resize", cols: x_size, rows: y_size});
    }
    screen_x = x_size;
    screen_y = y_size;
    // the cell size changes alone when the page is zoomed and the screen still fits the same columns and rows
    const [width, height] = char_size().map((size) => Math.max(Math.round(size), 1));
    if (force === true || cell_width !== width || cell_height !== height) {
        send_message({type: "cell size", width: width, height: height});
    }
    cell_width = width;
    cell_height = height;
}

// Flash the screen area, as a terminal's visual bell does.
function ring_bell() {
    const text = document.getElementById('text');
    text.classList.remove("bell");
    // a layout in between starts the animation again for a bell that rings while it runs
    void text.offsetWidth;
    text.classList.add("bell");
}

function show_notification(title, body) {
    try {
        new Notification(title, {body: body});
    } catch {
        // a browser that shows notifications only from a service worker refuses the constructor
    }
}

// Show a notification, or keep it until the user's permission is given.
// A browser asks for the permission only during a user action, so the page asks at the next key press or click.
function notify(title, body) {
    if (!("Notification" in window) || Notification.permission === "denied") {
        return;
    }
    if (Notification.permission === "granted") {
        show_notification(title, body);
        return;
    }
    pending_notification = {title: title, body: body};
}

function ask_notification_permission() {
    if (pending_notification === null) {
        return;
    }
    const waiting = pending_notification;
    pending_notification = null;
    Notification.requestPermission().then((permission) => {
        if (permission === "granted") {
            show_notification(waiting.title, waiting.body);
        }
    });
}

function copy_to_clipboard(text) {
    // undefined on a page that is not served over HTTPS or from localhost
    if (navigator.clipboard) {
        // refused when no user action came shortly before
        navigator.clipboard.writeText(text).catch(() => {});
    }
}

// Show the progress of a task in the status line: state is null to remove it.
function show_progress(state, percent) {
    const bar = document.getElementById('progress');
    bar.hidden = state === null;
    bar.className = state === null ? "" : state;
    if (state === "indeterminate") {
        bar.removeAttribute("value");
    } else {
        bar.value = percent;
    }
}

function on_message(event) {
    if (typeof event.data !== "string") {
        return;
    }
    if (event.data.startsWith("{")) {
        const command = JSON.parse(event.data);
        switch (command.type) {
            case "title":
                document.title = command.title === null ? page_title : command.title;
                break;
            case "bell":
                ring_bell();
                break;
            case "notify":
                notify(command.title, command.body);
                break;
            case "clipboard":
                copy_to_clipboard(command.text);
                break;
            case "progress":
                show_progress(command.state, command.percent);
                break;
            default:
                // the page and the screen come from the same release, so an unknown command is a defect
                console.error("Unknown command from the server:", command.type);
        }
        return;
    }
    // the newline that ends the last row
    render_update(event.data.endsWith("\n") ? event.data.slice(0, -1) : event.data);
}

function send_color_scheme() {
    send_message({type: "color scheme", scheme: dark_scheme.matches ? "dark" : "light"});
}

function on_close() {
    socket = null;
    document.title = page_title;
    show_progress(null, 0);
    set_status("Connection Closed");
}

function start() {
    set_status("Connecting");
    page_title = document.title;
    socket = new WebSocket(websocket_url());
    socket.addEventListener("open", () => {
        set_status("Connected");
        on_resize(true);
        send_color_scheme();
    });
    socket.addEventListener("message", on_message);
    socket.addEventListener("close", on_close);

    document.addEventListener("keydown", on_keydown);
    // before the handlers above, while the key press or click still counts as a user action
    document.addEventListener("keydown", ask_notification_permission, {capture: true});
    document.addEventListener("pointerdown", ask_notification_permission, {capture: true});
    document.getElementById('text').addEventListener("animationend", (e) => e.currentTarget.classList.remove("bell"));
    window.addEventListener("resize", on_resize);
    window.addEventListener("focus", () => send_message({type: "focus", focused: true}));
    window.addEventListener("blur", () => send_message({type: "focus", focused: false}));
    dark_scheme.addEventListener("change", send_color_scheme);

    const text = document.getElementById('text');
    text.addEventListener("pointerdown", on_pointerdown);
    text.addEventListener("pointermove", on_pointermove);
    text.addEventListener("pointerup", on_pointerup);
    text.addEventListener("pointercancel", on_pointercancel);
    text.addEventListener("lostpointercapture", on_pointercancel);
    // not passive, so the page does not scroll while the application takes the wheel
    text.addEventListener("wheel", on_wheel, {passive: false});
    // the right button goes to the application rather than opening the browser's menu
    text.addEventListener("contextmenu", (e) => e.preventDefault());
    setInterval(on_resize, check_font_delay);
}

start();
