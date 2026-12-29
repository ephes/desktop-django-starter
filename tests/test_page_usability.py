"""What a user sees and clicks: the page scripts run in Node.js against small stubs."""

from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest
from django.urls import reverse

from example_app.models import Item
from tasks_demo.models import SimulatedTask

CSS = (
    Path(__file__).resolve().parents[1]
    / "src/desktop_django_starter/static/desktop_django_starter/app.css"
).read_text(encoding="utf-8")


def page_script(client, url: str, marker: str) -> str:
    page = client.get(url).content.decode()
    return next(
        block.split("</script>")[0] for block in page.split("<script>")[1:] if marker in block
    )


def run_node(harness: str, script: str, **env: str) -> None:
    prelude = (
        "const assert = require('node:assert/strict'); const vm = require('node:vm');"
        f"const SCRIPT = {json.dumps(script)};"
    )
    result = subprocess.run(
        ["node", "-e", prelude + harness],
        capture_output=True,
        text=True,
        timeout=30,
        env={**os.environ, **env},
    )
    assert result.returncode == 0, result.stderr


def css_rule(selector: str) -> str:
    match = re.search(rf"^{re.escape(selector)} \{{(.*?)\}}", CSS, re.MULTILINE | re.DOTALL)
    assert match, selector
    return match[1]


def test_hidden_elements_stay_hidden_despite_button_styles() -> None:
    # Without it, "Open App Data Folder" is a dead button outside the shells.
    assert "display: none !important" in css_rule("[hidden]")


def test_long_words_wrap_instead_of_widening_the_page() -> None:
    assert "overflow-wrap: break-word" in css_rule("body")


def contrast(foreground: str, background: str, alpha: float = 1) -> float:
    def channels(color: str) -> list[int]:
        return [int(color[i : i + 2], 16) for i in (1, 3, 5)]

    def luminance(rgb: list[float]) -> float:
        linear = [
            c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
            for c in (value / 255 for value in rgb)
        ]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    back = channels(background)
    fore = [f * alpha + b * (1 - alpha) for f, b in zip(channels(foreground), back, strict=True)]
    light, dark = sorted((luminance(fore), luminance(back)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


@pytest.mark.parametrize("selector", [".topnav-links a", ".site-footer"])
def test_muted_text_on_the_dark_bars_is_readable(selector: str) -> None:
    dark = re.search(r"--dark:\s*(#\w{6})", CSS)
    alpha = re.search(r"\n    color: rgba\(255, 255, 255, ([\d.]+)\)", css_rule(selector))
    assert dark and alpha
    assert contrast("#FFFFFF", dark[1], float(alpha[1])) >= 4.5


@pytest.mark.parametrize("selector", [".status-done", ".task-result-value", ".task-result-error"])
def test_small_status_text_is_readable(selector: str) -> None:
    token = re.search(r"\n    color: var\((--[\w-]+)\)", css_rule(selector))
    assert token
    color = re.search(rf"{token[1]}:\s*(#\w{{6}})", CSS)
    assert color
    # #E7F3F2 is the darkest tint behind these texts (10% teal on white).
    assert contrast(color[1], "#E7F3F2") >= 4.5


@pytest.mark.django_db
def test_impatient_second_submit_is_ignored(client) -> None:
    script = page_script(client, reverse("example_app:item-create"), "BLOCK_MS")
    harness = r"""
const listeners = {};
const target = {addEventListener(event, fn) {listeners[event] = fn;}};
let now = 0;
vm.runInNewContext(SCRIPT, {document: target, window: target, Date: {now() {return now;}}});
function submit(form, prevented = false) {
    const event = {
        target: form, defaultPrevented: prevented,
        preventDefault() {this.defaultPrevented = true;},
    };
    listeners.submit(event);
    return !event.defaultPrevented;
}
const form = {};
submit(form, true);  // Refused by the form's own validation.
assert.equal(submit(form), true);
assert.equal(submit(form), false);
assert.equal(submit({}), true);
listeners.pageshow();
assert.equal(submit(form), true);
now = 4000;
assert.equal(submit(form), false);
now = 6000;  // The user stopped the first submit and is still on the page.
assert.equal(submit(form), true);
"""
    run_node(harness, script)


@pytest.mark.django_db
def test_form_errors_are_announced_with_their_field(client) -> None:
    script = page_script(client, reverse("example_app:item-create"), "item-form")
    harness = r"""
const listeners = {};
function field(id) {
    const classes = new Set();
    const attributes = {};
    return {
        id, value: '', attributes,
        classList: {
            add(name) {classes.add(name);}, remove(name) {classes.delete(name);},
            contains(name) {return classes.has(name);},
        },
        setAttribute(name, value) {attributes[name] = value;},
        removeAttribute(name) {delete attributes[name];},
        focus() {},
        parentNode: {
            message: null,
            appendChild(node) {this.message = node; node.remove = () => {this.message = null;};},
            querySelector() {return this.message;},
        },
    };
}
const title = field('id_title');
const notes = field('id_notes');
const form = {
    addEventListener(event, fn) {listeners[event] = fn;},
    querySelector(selector) {
        if (selector === '.has-error') return title;
        return selector.includes('title') ? title : notes;
    },
    querySelectorAll() {return [title, notes].filter(f => f.classList.contains('has-error'));},
};
vm.runInNewContext(SCRIPT, {
    document: {getElementById() {return form;}, createElement() {return {};}},
});
let prevented = 0;
listeners.submit({preventDefault() {prevented++;}});
assert.equal(prevented, 1);
assert.equal(title.attributes['aria-invalid'], 'true');
assert.equal(title.attributes['aria-describedby'], title.parentNode.message.id);
listeners.input({target: title});
assert.deepEqual(title.attributes, {});
assert.equal(title.parentNode.message, null);
"""
    run_node(harness, script)


@pytest.mark.django_db
def test_list_shows_the_time_of_the_users_computer(client) -> None:
    Item.objects.create(title="Night Owl", notes="Awake")
    Item.objects.update(updated_at=datetime(2026, 7, 31, 22, 5, tzinfo=UTC))
    url = reverse("example_app:item-list")
    assert 'datetime="2026-07-31T22:05:00+00:00"' in client.get(url).content.decode()
    harness = r"""
let shown;
const time = {
    dateTime: '2026-07-31T22:05:00+00:00',
    replaceChildren(...nodes) {shown = nodes;},
};
vm.runInNewContext(SCRIPT, {document: {
    querySelectorAll() {return [time];},
    createElement(name) {return name;},
}});
assert.deepEqual([...shown], ['2026-08-01', 'br', '00:05']);
"""
    run_node(harness, page_script(client, url, "time[datetime]"), TZ="Europe/Berlin")


@pytest.mark.django_db
def test_row_actions_name_their_pony(client) -> None:
    Item.objects.create(title='Zoë "Zo"', notes="Awake")
    page = client.get(reverse("example_app:item-list")).content.decode()
    assert 'aria-label="Edit Zoë &quot;Zo&quot;"' in page
    assert 'aria-label="Release Zoë &quot;Zo&quot;"' in page


ROUTINES_HARNESS = r"""
const elements = {};
const listeners = {};
const intervals = [];
let metas = [];
let respond;
function element(id) {
    return elements[id] ||= {
        hidden: true, textContent: '', innerHTML: '',
        addEventListener(event, fn) {listeners[id] = fn;},
        scrollIntoView() {scrolled.push(id);},
    };
}
const scrolled = [];
let now = Date.parse('2026-12-29T10:00:05Z');
class FakeDate extends Date {static now() {return now;}}
vm.runInNewContext(SCRIPT, {
    Date: FakeDate,
    document: {
        cookie: 'csrftoken=synthetic',
        getElementById: element,
        querySelectorAll(selector) {return selector.includes('data-completed') ? metas : [];},
        createElement() {return {set textContent(value) {this.innerHTML = value;}};},
    },
    fetch(url) {return respond(url);},
    setTimeout() {return 1;},
    clearTimeout() {},
    setInterval(fn) {intervals.push(fn);},
    console: {error() {}},
});
const error = element('run-task-error');
"""


@pytest.mark.django_db
def test_routine_buttons_report_failures(client) -> None:
    script = page_script(client, reverse("tasks_demo:task-list"), "RUN_URL")
    harness = r"""
(async () => {
    const settle = () => new Promise(resolve => setImmediate(resolve));
    respond = () => Promise.reject(new TypeError('offline'));
    listeners['run-task-btn']();
    await settle();
    assert.equal(error.hidden, false);
    assert.match(error.textContent, /could not be started/);
    scrolled.length = 0;
    listeners['clear-tasks-btn']();
    await settle();
    assert.match(error.textContent, /could not be cleared/);
    assert.deepEqual(scrolled, ['run-task-error']);
    respond = () => Promise.resolve({ok: false, status: 500});
    error.textContent = '';
    listeners['clear-tasks-btn']();
    await settle();
    assert.match(error.textContent, /could not be cleared/);
    respond = () => Promise.resolve({ok: true, json: () => Promise.resolve({tasks: []})});
    listeners['clear-tasks-btn']();
    await settle();
    assert.equal(error.hidden, true);
})();
"""
    run_node(ROUTINES_HARNESS + harness, script)


@pytest.mark.django_db
def test_finished_routines_keep_their_age_and_name_their_status(client) -> None:
    SimulatedTask.objects.create(label="Hay", status=SimulatedTask.Status.FAILED)
    url = reverse("tasks_demo:task-list")
    assert 'role="img" aria-label="Failed"' in client.get(url).content.decode()
    harness = r"""
(async () => {
    respond = () => Promise.resolve({ok: true, json: () => Promise.resolve({tasks: [{
        id: 1, label: 'Hay', status: 'DONE', result: 'Done.', duration: 4.5,
        completed_at: '2026-12-29T10:00:00Z',
    }]})});
    listeners['clear-tasks-btn']();
    await new Promise(resolve => setImmediate(resolve));
    const html = element('task-list').innerHTML;
    assert.match(html, /role="img" aria-label="Done"/);
    const row = html.match(/data-completed="([^"]+)" data-duration="([^"]+)">([^<]+)</);
    assert.equal(row[3], '4.5s \u00b7 5s ago');
    // Nothing is polled any more, but the page stays open.
    metas = [{dataset: {completed: row[1], duration: row[2]}, textContent: row[3]}];
    now += 10 * 60 * 1000;
    intervals.forEach(tick => tick());
    assert.equal(metas[0].textContent, '4.5s \u00b7 10m ago');
})();
"""
    run_node(ROUTINES_HARNESS + harness, page_script(client, url, "RUN_URL"))
