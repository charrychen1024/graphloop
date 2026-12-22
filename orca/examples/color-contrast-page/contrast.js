(function (root, factory) {
  "use strict";
  var api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  } else {
    root.Contrast = api;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var HEX_PATTERN = /^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/;

  function parseHex(value) {
    if (typeof value !== "string" || !HEX_PATTERN.test(value)) {
      return null;
    }
    var body = value.slice(1);
    if (body.length === 3) {
      body =
        body.charAt(0) +
        body.charAt(0) +
        body.charAt(1) +
        body.charAt(1) +
        body.charAt(2) +
        body.charAt(2);
    }
    var number = parseInt(body, 16);
    return {
      r: (number >> 16) & 255,
      g: (number >> 8) & 255,
      b: number & 255
    };
  }

  function channelToLinear(channel) {
    var c = channel / 255;
    if (c <= 0.03928) {
      return c / 12.92;
    }
    return Math.pow((c + 0.055) / 1.055, 2.4);
  }

  function relativeLuminance(rgb) {
    return (
      0.2126 * channelToLinear(rgb.r) +
      0.7152 * channelToLinear(rgb.g) +
      0.0722 * channelToLinear(rgb.b)
    );
  }

  function contrastRatio(foregroundHex, backgroundHex) {
    var foreground = parseHex(foregroundHex);
    if (!foreground) {
      throw new TypeError("invalid color: " + String(foregroundHex));
    }
    var background = parseHex(backgroundHex);
    if (!background) {
      throw new TypeError("invalid color: " + String(backgroundHex));
    }
    var foregroundLuminance = relativeLuminance(foreground);
    var backgroundLuminance = relativeLuminance(background);
    var lighter = Math.max(foregroundLuminance, backgroundLuminance);
    var darker = Math.min(foregroundLuminance, backgroundLuminance);
    return (lighter + 0.05) / (darker + 0.05);
  }

  function evaluate(foregroundHex, backgroundHex) {
    var ratio = contrastRatio(foregroundHex, backgroundHex);
    return {
      ratio: ratio,
      aaNormal: ratio >= 4.5,
      aaLarge: ratio >= 3.0,
      aaaNormal: ratio >= 7.0,
      aaaLarge: ratio >= 4.5
    };
  }

  return {
    parseHex: parseHex,
    relativeLuminance: relativeLuminance,
    contrastRatio: contrastRatio,
    evaluate: evaluate
  };
});