import sys

USAGE = "usage: contrast.py FOREGROUND BACKGROUND\n"
HEX_DIGITS = "0123456789abcdefABCDEF"


def fail(message):
    sys.stderr.write(USAGE)
    sys.stderr.write("contrast: " + message + "\n")
    sys.exit(2)


def parse_color(text):
    if not text.startswith("#"):
        fail("invalid color: '%s' (expected #RGB or #RRGGBB)" % text)
    digits = text[1:]
    length = len(digits)
    if length != 3 and length != 6:
        fail("invalid color: '%s' (expected #RGB or #RRGGBB)" % text)
    for char in digits:
        if char not in HEX_DIGITS:
            fail("invalid color: '%s' (expected #RGB or #RRGGBB)" % text)
    if length == 3:
        digits = digits[0] * 2 + digits[1] * 2 + digits[2] * 2
    return digits


def linearize(value):
    channel = value / 255.0
    if channel <= 0.03928:
        return channel / 12.92
    return ((channel + 0.055) / 1.055) ** 2.4


def luminance(digits):
    red = linearize(int(digits[0:2], 16))
    green = linearize(int(digits[2:4], 16))
    blue = linearize(int(digits[4:6], 16))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def verdict(ratio, threshold):
    if ratio >= threshold:
        return "PASS"
    return "FAIL"


def main():
    if len(sys.argv) != 3:
        fail("expected exactly 2 arguments, got %d" % (len(sys.argv) - 1))
    foreground = parse_color(sys.argv[1])
    background = parse_color(sys.argv[2])
    foreground_luminance = luminance(foreground)
    background_luminance = luminance(background)
    lighter = max(foreground_luminance, background_luminance)
    darker = min(foreground_luminance, background_luminance)
    ratio = (lighter + 0.05) / (darker + 0.05)
    lines = [
        "ratio=%.2f" % ratio,
        "aa_normal=" + verdict(ratio, 4.5),
        "aa_large=" + verdict(ratio, 3.0),
        "aaa_normal=" + verdict(ratio, 7.0),
        "aaa_large=" + verdict(ratio, 4.5),
    ]
    sys.stdout.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
