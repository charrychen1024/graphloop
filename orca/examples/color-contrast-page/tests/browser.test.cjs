"use strict";

const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { spawn } = require("node:child_process");
const { pathToFileURL } = require("node:url");

const ROOT = path.resolve(__dirname, "..");
const INDEX_PATH = path.join(ROOT, "index.html");
const CHROME =
  process.env.CHROME_BIN ||
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function poll(fn, timeoutMs, intervalMs, label) {
  const deadline = Date.now() + timeoutMs;
  let lastError = null;
  while (Date.now() < deadline) {
    try {
      const value = await fn();
      if (value) {
        return value;
      }
    } catch (error) {
      lastError = error;
    }
    await delay(intervalMs);
  }
  const detail = lastError ? `: ${lastError.message}` : "";
  throw new Error(`timed out waiting for ${label}${detail}`);
}

async function waitForDevToolsPort(profileDir, chromeProcess, getStderr) {
  const portFile = path.join(profileDir, "DevToolsActivePort");
  return poll(
    () => {
      if (chromeProcess.exitCode !== null) {
        throw new Error(
          `Chrome exited early (code ${chromeProcess.exitCode}). stderr: ${getStderr()}`
        );
      }
      if (!fs.existsSync(portFile)) {
        return null;
      }
      const firstLine = fs.readFileSync(portFile, "utf8").split(/\r?\n/)[0];
      const port = Number.parseInt(firstLine, 10);
      return Number.isInteger(port) && port > 0 ? port : null;
    },
    10000,
    50,
    `DevToolsActivePort in ${profileDir}. stderr: ${getStderr()}`
  );
}

function waitForExit(child, timeoutMs) {
  return new Promise((resolve) => {
    if (child.exitCode !== null || child.signalCode !== null) {
      resolve(true);
      return;
    }
    const timer = setTimeout(() => {
      child.removeListener("exit", onExit);
      resolve(false);
    }, timeoutMs);
    function onExit() {
      clearTimeout(timer);
      resolve(true);
    }
    child.once("exit", onExit);
  });
}

function createCdp(ws) {
  let nextId = 0;
  const pending = new Map();
  const events = [];

  ws.addEventListener("message", (event) => {
    const message = JSON.parse(event.data);
    if (typeof message.id === "number") {
      const waiter = pending.get(message.id);
      if (!waiter) {
        return;
      }
      pending.delete(message.id);
      if (message.error) {
        waiter.reject(new Error(`CDP ${waiter.method} failed: ${message.error.message}`));
      } else {
        waiter.resolve(message.result);
      }
      return;
    }
    events.push(message);
  });

  function send(method, params = {}, sessionId) {
    const id = ++nextId;
    const payload = { id, method, params };
    if (sessionId) {
      payload.sessionId = sessionId;
    }
    return new Promise((resolve, reject) => {
      pending.set(id, { resolve, reject, method });
      ws.send(JSON.stringify(payload));
    });
  }

  return { send, events };
}

const PAGE_SNAPSHOT_EXPRESSION = `(() => {
  const colorInputs = document.querySelectorAll('input[type="color"]');
  const byId = (id) => document.getElementById(id);
  const fg = byId("fg-color");
  const bg = byId("bg-color");
  const preview = byId("preview");
  const previewText = byId("preview-text");
  const ratio = byId("ratio");
  const text = (id) => {
    const el = byId(id);
    return el ? el.textContent : null;
  };
  return {
    colorInputCount: colorInputs.length,
    fgValue: fg ? fg.value : null,
    bgValue: bg ? bg.value : null,
    ratio: ratio ? ratio.textContent : null,
    aaNormal: text("aa-normal"),
    aaLarge: text("aa-large"),
    aaaNormal: text("aaa-normal"),
    aaaLarge: text("aaa-large"),
    previewBackground: preview ? getComputedStyle(preview).backgroundColor : null,
    previewTextColor: previewText ? getComputedStyle(previewText).color : null
  };
})()`;

const UPDATE_EXPRESSION = (foreground, background) => `(() => {
  const fg = document.getElementById("fg-color");
  const bg = document.getElementById("bg-color");
  fg.value = ${JSON.stringify(foreground)};
  fg.dispatchEvent(new Event("input", { bubbles: true }));
  bg.value = ${JSON.stringify(background)};
  bg.dispatchEvent(new Event("input", { bubbles: true }));
  return true;
})()`;

test(
  "chrome shows 21.00 default and updates live to 4.48 on white",
  { timeout: 60000 },
  async () => {
    assert.ok(fs.existsSync(INDEX_PATH), `missing page: ${INDEX_PATH}`);
    assert.ok(
      fs.existsSync(CHROME),
      `Chrome executable not found at ${CHROME}; install Chrome or set CHROME_BIN`
    );

    const profileDir = fs.mkdtempSync(path.join(os.tmpdir(), "gl-contrast-chrome-"));
    let chromeProcess = null;
    let ws = null;
    let stderr = "";

    try {
      chromeProcess = spawn(
        CHROME,
        [
          "--headless=new",
          "--disable-gpu",
          "--no-first-run",
          "--no-default-browser-check",
          "--remote-debugging-port=0",
          `--user-data-dir=${profileDir}`,
          "about:blank"
        ],
        { stdio: ["ignore", "ignore", "pipe"] }
      );
      chromeProcess.stderr.setEncoding("utf8");
      chromeProcess.stderr.on("data", (chunk) => {
        stderr += chunk;
      });

      const port = await waitForDevToolsPort(profileDir, chromeProcess, () => stderr);

      const versionResponse = await fetch(`http://127.0.0.1:${port}/json/version`);
      assert.equal(versionResponse.ok, true, "could not read Chrome DevTools version");
      const version = await versionResponse.json();
      assert.equal(typeof version.webSocketDebuggerUrl, "string");

      ws = new WebSocket(version.webSocketDebuggerUrl);
      await new Promise((resolve, reject) => {
        ws.addEventListener("open", resolve, { once: true });
        ws.addEventListener(
          "error",
          () => reject(new Error(`could not connect to Chrome DevTools at port ${port}`)),
          { once: true }
        );
      });

      const cdp = createCdp(ws);
      const { targetId } = await cdp.send("Target.createTarget", {
        url: pathToFileURL(INDEX_PATH).href
      });
      const { sessionId } = await cdp.send("Target.attachToTarget", {
        targetId,
        flatten: true
      });
      assert.equal(typeof sessionId, "string", "could not attach to page target");

      await cdp.send("Page.enable", {}, sessionId);
      await cdp.send("Runtime.enable", {}, sessionId);

      async function evaluate(expression) {
        const result = await cdp.send(
          "Runtime.evaluate",
          { expression, returnByValue: true, awaitPromise: true },
          sessionId
        );
        if (result.exceptionDetails) {
          throw new Error(
            `page evaluation failed: ${result.exceptionDetails.text || "unknown exception"}`
          );
        }
        return result.result ? result.result.value : undefined;
      }

      await poll(
        async () => {
          try {
            return (await evaluate("document.readyState")) === "complete";
          } catch (error) {
            return false;
          }
        },
        10000,
        50,
        "document.readyState === complete"
      );

      const initial = await evaluate(PAGE_SNAPSHOT_EXPRESSION);
      assert.equal(initial.colorInputCount, 2, "expected exactly two color inputs");
      assert.equal(initial.fgValue, "#ffffff");
      assert.equal(initial.bgValue, "#000000");
      assert.equal(initial.ratio, "21.00");
      assert.equal(initial.aaNormal, "PASS");
      assert.equal(initial.aaLarge, "PASS");
      assert.equal(initial.aaaNormal, "PASS");
      assert.equal(initial.aaaLarge, "PASS");
      assert.equal(initial.previewBackground, "rgb(0, 0, 0)");
      assert.equal(initial.previewTextColor, "rgb(255, 255, 255)");

      await evaluate(UPDATE_EXPRESSION("#777777", "#ffffff"));
      const updated = await evaluate(PAGE_SNAPSHOT_EXPRESSION);
      assert.equal(updated.fgValue, "#777777");
      assert.equal(updated.bgValue, "#ffffff");
      assert.equal(updated.ratio, "4.48");
      assert.equal(updated.aaNormal, "FAIL");
      assert.equal(updated.aaLarge, "PASS");
      assert.equal(updated.aaaNormal, "FAIL");
      assert.equal(updated.aaaLarge, "FAIL");
      assert.equal(updated.previewBackground, "rgb(255, 255, 255)");
      assert.equal(updated.previewTextColor, "rgb(119, 119, 119)");

      await evaluate(UPDATE_EXPRESSION("#ffffff", "#777777"));
      const swapped = await evaluate(PAGE_SNAPSHOT_EXPRESSION);
      assert.equal(swapped.fgValue, "#ffffff");
      assert.equal(swapped.bgValue, "#777777");
      assert.equal(swapped.ratio, "4.48");
      assert.equal(swapped.aaNormal, "FAIL");
      assert.equal(swapped.aaLarge, "PASS");
      assert.equal(swapped.aaaNormal, "FAIL");
      assert.equal(swapped.aaaLarge, "FAIL");
      assert.equal(swapped.previewBackground, "rgb(119, 119, 119)");
      assert.equal(swapped.previewTextColor, "rgb(255, 255, 255)");

      await delay(200);
      const pageErrors = cdp.events.filter(
        (event) =>
          event.method === "Runtime.exceptionThrown" ||
          (event.method === "Runtime.consoleAPICalled" &&
            event.params &&
            event.params.type === "error")
      );
      assert.equal(
        pageErrors.length,
        0,
        `page reported errors: ${JSON.stringify(pageErrors.map((event) => event.method))}`
      );
    } finally {
      if (ws) {
        try {
          ws.close();
        } catch (error) {
          // ignore close failures during cleanup
        }
      }
      if (chromeProcess) {
        chromeProcess.kill("SIGTERM");
        const exited = await waitForExit(chromeProcess, 5000);
        if (!exited) {
          chromeProcess.kill("SIGKILL");
          await waitForExit(chromeProcess, 2000);
        }
      }
      fs.rmSync(profileDir, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
    }
  }
);