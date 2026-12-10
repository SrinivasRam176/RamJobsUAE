"""Generate an owner-triggered form-filling adapter for explicitly permitted pages."""

import json
from urllib.parse import urlsplit

from application_engine import ApplicationError, public_link

FIELDS = ("name", "email", "phone", "summary", "cover_letter")
SUPPORTED_TAGS = ("INPUT", "TEXTAREA")
SUPPORTED_INPUTS = ("text", "email", "tel", "url", "search")


def adapter(form_url, permission_url, selectors):
    """Return a bookmarklet containing selectors but no personal data."""
    public_link(form_url)
    public_link(permission_url)
    page = urlsplit(form_url)
    if page.query or page.fragment or not selectors or not set(selectors).issubset(FIELDS):
        raise ApplicationError("Use an exact form page and supported fields.")
    if any(not isinstance(value, str) or not value.strip() or len(value) > 150 for value in selectors.values()):
        raise ApplicationError("Check the permitted form selectors.")
    config = json.dumps(
        {"origin": f"{page.scheme}://{page.netloc}", "path": page.path or "/", "selectors": dict(selectors),
         "tags": SUPPORTED_TAGS, "types": SUPPORTED_INPUTS},
        ensure_ascii=True, separators=(",", ":"),
    )
    script = """
(() => {
  const config = CONFIG;
  if (location.origin !== config.origin || location.pathname !== config.path || window.top !== window) {
    alert("Open the configured employer form to use this adapter."); return;
  }
  const raw = prompt("Paste the RamJobsUAE field JSON. Review the form before submitting.");
  if (!raw || raw.length > 25000) return;
  let data;
  try { data = JSON.parse(raw); } catch (_) { alert("The field JSON is invalid."); return; }
  if (!data || typeof data !== "object" || Array.isArray(data)) return;
  let filled = 0;
  for (const [key, selector] of Object.entries(config.selectors)) {
    if (!Object.prototype.hasOwnProperty.call(data, key) || typeof data[key] !== "string") continue;
    let matches;
    try { matches = document.querySelectorAll(selector); } catch (_) { continue; }
    if (matches.length !== 1) continue;
    const field = matches[0];
    if (/captcha|challenge|verification/i.test([field.name, field.id, field.autocomplete].join(" "))) continue;
    if (!config.tags.includes(field.tagName) || field.disabled || field.readOnly ||
        !field.form || !field.getClientRects().length ||
        (field.tagName === "INPUT" && !config.types.includes(field.type))) continue;
    const prototype = field.tagName === "INPUT" ? HTMLInputElement.prototype : HTMLTextAreaElement.prototype;
    Object.getOwnPropertyDescriptor(prototype, "value").set.call(field, data[key]);
    field.dispatchEvent(new Event("input", {bubbles: true}));
    field.dispatchEvent(new Event("change", {bubbles: true}));
    filled++;
  }
  alert("Filled " + filled + " fields. Review the values and submit yourself if appropriate.");
})();
"""
    return "javascript:" + "".join(line.strip() for line in script.replace("CONFIG", config).splitlines())
