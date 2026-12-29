const test = require("node:test");
const assert = require("node:assert/strict");
const net = require("node:net");
const http = require("node:http");
const { once } = require("node:events");
const { loadMain } = require("./main-test-harness.cjs");

async function peer(t, handler, raw = false) {
  const sockets = new Set();
  const server = raw ? net.createServer(handler) : http.createServer(handler);
  server.on("connection", (socket) => {
    sockets.add(socket);
    socket.on("error", () => {});
    socket.on("close", () => sockets.delete(socket));
  });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  t.after(async () => {
    for (const socket of sockets) socket.destroy();
    await new Promise((resolve) => server.close(resolve));
  });
  return `http://127.0.0.1:${server.address().port}`;
}

// A clock that never reaches the deadline: these answers must be judged by
// their content, and a slow machine must not turn them into a timeout.
const stoppedClock = () => ({ performance: { now: () => 0 }, setTimeout: () => undefined });
const hangGuard = { timeout: 30000 };

for (const [name, reply] of [
  ["oversized", "HTTP/1.1 200 OK\r\n\r\n" + JSON.stringify({ padding: "é".repeat(9000) })],
  ["truncated", "HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n{}"],
  ["malformed", "HTTP/1.1 200 OK\r\n\r\nnot json"],
  ["status", "HTTP/1.1 503 Unavailable\r\n\r\n{}"]
]) {
  test(`activity rejects ${name} response`, hangGuard, async (t) => {
    const url = await peer(t, (socket) => socket.end(reply), true);
    await assert.rejects(loadMain({}, stoppedClock()).getActivity(url));
  });
}

test("activity accepts a tiny complete count object", hangGuard, async (t) => {
  const url = await peer(t, (_req, res) => res.end('{"running_tasks":1,"queued_tasks":2}'));
  const counts = await loadMain({}, stoppedClock()).getActivity(url);
  assert.equal(counts.running_tasks, 1);
  assert.equal(counts.queued_tasks, 2);
});

test("activity deadline closes a body trickle and clears owned timers", hangGuard, async (t) => {
  let closed;
  const disconnected = new Promise((resolve) => { closed = resolve; });
  const url = await peer(t, (socket) => {
    socket.write("HTTP/1.1 200 OK\r\n\r\n");
    let sent = 0;
    const timer = setInterval(() => {
      socket.write(" ");
      // The deadline passes while the body still trickles in.
      if (++sent === 3) for (const { fn } of timers) fn();
    }, 10);
    socket.on("close", () => { clearInterval(timer); closed(); });
  }, true);
  const timers = new Set();
  const delays = [];
  const main = loadMain({}, {
    setTimeout: (fn, ms) => {
      const timer = { fn };
      timers.add(timer);
      delays.push(ms);
      return timer;
    },
    clearTimeout: (timer) => timers.delete(timer)
  });
  await assert.rejects(main.getActivity(url), /timed out/);
  // One deadline for the whole answer: received bytes do not extend it.
  assert.deepEqual(delays, [1000]);
  assert.equal(timers.size, 0);
  await disconnected;
});

test("activity rejects a protocol switch immediately", hangGuard, async (t) => {
  const url = await peer(t, (socket) => {
    socket.end("HTTP/1.1 101 Switching Protocols\r\nConnection: Upgrade\r\nUpgrade: synthetic\r\n\r\n");
  }, true);
  await assert.rejects(loadMain({}, stoppedClock()).getActivity(url), /101/);
});

test("activity rejects a complete body that is not valid UTF-8", hangGuard, async (t) => {
  const body = Buffer.concat([Buffer.from('{"running_tasks":"'), Buffer.from([0xff]), Buffer.from('"}')]);
  const url = await peer(t, (socket) => {
    socket.end(Buffer.concat([Buffer.from(`HTTP/1.1 200 OK\r\nContent-Length: ${body.length}\r\n\r\n`), body]));
  }, true);
  await assert.rejects(loadMain({}, stoppedClock()).getActivity(url), /not valid UTF-8/);
});
