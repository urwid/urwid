
PYTHON_SOURCE=$(shell echo */*.py.keys)
TARGETS=${PYTHON_SOURCE:.py.keys=1.png}
TOOLS=tools/screenshots.py
# an interpreter with urwid's requirements, such as the checkout's virtual environment's
PYTHON ?= python3
EXTERNAL_PROGRAMS=resvg magick

.PHONY: all clean ${EXTERNAL_PROGRAMS}

all: ${TARGETS}

${TARGETS}: %1.png: %.py %.py.keys ${TOOLS} ${EXTERNAL_PROGRAMS}
	${PYTHON} tools/screenshots.py $<

${EXTERNAL_PROGRAMS}:
	@which $@ > /dev/null || (echo "Need to install $@"; exit 1)

apt-get-dependencies:
	sudo apt-get install resvg imagemagick fonts-dejavu-core fonts-noto-core fonts-noto-cjk fonts-noto-color-emoji

clean:
	rm -f ${TARGETS}
