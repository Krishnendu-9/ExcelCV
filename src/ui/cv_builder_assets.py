"""The CSS and JavaScript the resume builder page injects: its layout, the live
preview updates and the bridges between its components and Streamlit."""

from __future__ import annotations

import streamlit as st
import streamlit.components.v1 as components

from src.ui.cv_builder_constants import ACCENT_COLORS


def _inject_reset_popup_native_js() -> None:
    components.html(
        """<script>
(function () {
  var w = window.parent && window.parent !== window ? window.parent : window;
  var doc = w.document;

  function closeResetPopup() {
    try { doc.body.classList.remove('cvb-reset-open'); } catch (_e) {}
  }
  function openResetPopup() {
    try { doc.body.classList.add('cvb-reset-open'); } catch (_e) {}
  }

  closeResetPopup();

  function onClick(evt) {
    var t = evt && evt.target;
    if (!t) return;

    var openBtn = t.closest && t.closest('.cvb-reset-open-native');
    if (openBtn) {
      evt.preventDefault();
      evt.stopPropagation();
      openResetPopup();
      return;
    }

    var cancelBtn = t.closest && t.closest('.cvb-reset-cancel-native');
    if (cancelBtn) {
      evt.preventDefault();
      evt.stopPropagation();
      closeResetPopup();
      return;
    }

    if (doc.body.classList.contains('cvb-reset-open')) {
      var panel = doc.querySelector('.st-key-cvb-reset-float-native');
      if (panel && !panel.contains(t)) {
        closeResetPopup();
      }
    }
  }
  function onKeydown(evt) {
    if (evt && evt.key === 'Escape') closeResetPopup();
  }

  // Replace the listeners every time this script runs. Coming back to the builder
  // reloads this iframe's document, and listeners created by the old document stop
  // running, so binding once per window left Reset unable to open its popup.
  var CLICK_KEY = '__excelcvResetPopupClick';
  var KEYDOWN_KEY = '__excelcvResetPopupKeydown';
  if (doc[CLICK_KEY]) doc.removeEventListener('click', doc[CLICK_KEY], true);
  if (w[KEYDOWN_KEY]) w.removeEventListener('keydown', w[KEYDOWN_KEY], true);
  doc[CLICK_KEY] = onClick;
  w[KEYDOWN_KEY] = onKeydown;
  doc.addEventListener('click', onClick, true);
  w.addEventListener('keydown', onKeydown, true);
})();
</script>""",
        height=0,
    )


def _inject_realtime_js() -> None:
    components.html(
        """<script>
(function() {
  var w = window.parent && window.parent !== window ? window.parent : window;
  var doc = w.document;
  var FIELD_BY_LABEL = {
    'Full Name': 'cvb_full_name',
    'Professional Title': 'cvb_prof_title',
    'Email': 'cvb_email',
    'Phone': 'cvb_phone',
    'Location': 'cvb_location',
    'Website': 'cvb_website',
    'LinkedIn': 'cvb_linkedin',
    'GitHub': 'cvb_github',
    'Summary': 'cvb_summary',
    'Professional Summary': 'cvb_summary'
  };
  var LINK_URL_KEYS = {
    linkedin: 'cvb_linkedin_url',
    website: 'cvb_website_url',
    github: 'cvb_github_url'
  };
  var LINK_URL_QUERY_KEYS = {
    linkedin: 'cvb_lurl_linkedin',
    website: 'cvb_lurl_website',
    github: 'cvb_lurl_github'
  };
  // Personal fields are resolved by widget key. Labels are reused: experience and
  // education entries have their own "Location" inputs, and resolving by label sent
  // them to the preview as the CV's location. FIELD_BY_LABEL is only a fallback for an
  // input without a key.
  var PERSONAL_KEYS = [
    'cvb_full_name', 'cvb_prof_title', 'cvb_email', 'cvb_phone', 'cvb_location',
    'cvb_linkedin', 'cvb_website', 'cvb_github', 'cvb_summary'
  ];
  var FIELD_BY_KEY = {
    cvb_linkedin_url: 'cvb_linkedin_url',
    cvb_website_url: 'cvb_website_url',
    cvb_github_url: 'cvb_github_url'
  };
  PERSONAL_KEYS.forEach(function(k) { FIELD_BY_KEY[k] = k; });

  function fieldFor(widgetKey, labelText) {
    if (widgetKey) return FIELD_BY_KEY[widgetKey] || '';
    return FIELD_BY_LABEL[labelText] || '';
  }

  function linkStateKeyForCf(cf) {
    if (LINK_URL_KEYS[cf]) return LINK_URL_KEYS[cf];
    if (String(cf || '').indexOf('proj-') === 0) return 'cvb_proj_link_url_' + String(cf).slice(5);
    if (String(cf || '').indexOf('cert-') === 0) return 'cvb_cert_link_url_' + String(cf).slice(5);
    return '';
  }

  function linkQueryKeyForCf(cf) {
    if (LINK_URL_QUERY_KEYS[cf]) return LINK_URL_QUERY_KEYS[cf];
    if (String(cf || '').indexOf('proj-') === 0) return 'cvb_lurl_proj_' + String(cf).slice(5);
    if (String(cf || '').indexOf('cert-') === 0) return 'cvb_lurl_cert_' + String(cf).slice(5);
    return '';
  }

  function getFieldValue(key) {
    var box = doc.querySelector('.st-key-' + key);
    var el = box ? box.querySelector('input, textarea') : null;
    return el ? String(el.value || '') : '';
  }

  function getWidgetKey(node) {
    function normKey(raw) {
      var key = String(raw || '').trim();
      if (!key) return '';
      if (key.indexOf('st-key-') === 0) key = key.slice(7);
      if (key.indexOf('cvb-') === 0) key = key.replace(/-/g, '_');
      return key.indexOf('cvb_') === 0 ? key : '';
    }

    var el = node;
    for (var depth = 0; el && depth < 120; depth++, el = el.parentElement) {
      if (!el) break;
      var classes = String(el.className || '').split(/\\s+/);
      for (var i = 0; i < classes.length; i++) {
        var key = normKey(classes[i]);
        if (key) return key;
      }
    }
    if (node && node.getAttribute) {
      var keyFromId = normKey(node.getAttribute('id'));
      if (keyFromId) return keyFromId;
      var keyFromName = normKey(node.getAttribute('name'));
      if (keyFromName) return keyFromName;
      var keyFromData = normKey(node.getAttribute('data-testid'));
      if (keyFromData) return keyFromData;
    }
    return '';
  }

  function getLabelText(container, input) {
    if (container) {
      var lbl = container.querySelector('label');
      if (lbl && lbl.textContent) {
        var txt = String(lbl.textContent || '').trim();
        if (txt) return txt;
      }
    }
    var aria = input && input.getAttribute ? String(input.getAttribute('aria-label') || '').trim() : '';
    if (aria) return aria;
    var ph = input && input.getAttribute ? String(input.getAttribute('placeholder') || '').trim() : '';
    if (ph) return ph;
    return '';
  }

  function broadcast(msg) {
    var iframes = doc.querySelectorAll('iframe');
    for (var i = 0; i < iframes.length; i++) {
      try { iframes[i].contentWindow.postMessage(msg, '*'); } catch(e) {}
    }
  }

  function syncAllPersonalFields() {
    for (var i = 0; i < PERSONAL_KEYS.length; i++) {
      var k = PERSONAL_KEYS[i];
      broadcast({ type: 'cv-rt-update', field: k, value: getFieldValue(k) });
    }
    ['linkedin', 'website', 'github'].forEach(function(cf) {
      var urlInput = getUrlInputFromField(cf);
      if (!urlInput) return;
      var key = LINK_URL_KEYS[cf];
      if (!key) return;
      broadcast({ type: 'cv-rt-update', field: key, value: String(urlInput.value || '') });
    });
  }

  function hasAnyPersonalInput() {
    for (var i = 0; i < PERSONAL_KEYS.length; i++) {
      if (getFieldValue(PERSONAL_KEYS[i]).trim().length > 0) return true;
    }
    var linkKinds = ['linkedin', 'website', 'github'];
    for (var j = 0; j < linkKinds.length; j++) {
      var urlInput = getUrlInputFromField(linkKinds[j]);
      if (urlInput && String(urlInput.value || '').trim().length > 0) return true;
    }
    return false;
  }

  function looksLikeExplicitUrl(cf, raw) {
    var v = String(raw || '').trim();
    if (!v) return false;
    var lower = v.toLowerCase();
    if (lower.indexOf('http://') === 0 || lower.indexOf('https://') === 0 || lower.indexOf('www.') === 0) return true;
    if (cf === 'linkedin') return lower.indexOf('linkedin.com/') >= 0;
    if (cf === 'github') return lower.indexOf('github.com/') >= 0;
    if (cf === 'website') return v.indexOf('.') >= 0;
    if (String(cf || '').indexOf('proj-') === 0 || String(cf || '').indexOf('cert-') === 0) return v.indexOf('.') >= 0;
    return false;
  }

  function getUrlInputFromField(cf) {
    var host = doc.querySelector('.st-key-cvb-link-url-' + cf);
    if (!host) return null;
    return host.querySelector('input');
  }

  function persistLinkUrlQuery(cf, nextUrl) {
    try {
      var key = linkQueryKeyForCf(cf);
      if (!key) return;
      var url = new URL(w.location.href);
      if (String(nextUrl || '').trim()) {
        url.searchParams.set(key, String(nextUrl || '').trim());
      } else {
        url.searchParams.delete(key);
      }
      w.history.replaceState({}, '', url.toString());
    } catch (_) {}
  }

  function setInputValue(input, value) {
    if (!input) return;
    var ownerWin = (input.ownerDocument && input.ownerDocument.defaultView) || w;
    try {
      var proto = ownerWin.HTMLInputElement && ownerWin.HTMLInputElement.prototype;
      var setter = proto ? Object.getOwnPropertyDescriptor(proto, 'value') : null;
      if (setter && setter.set) setter.set.call(input, value);
      else input.value = value;
    } catch (_) {
      input.value = value;
    }
    var InputEventCtor = ownerWin.Event || Event;
    input.dispatchEvent(new InputEventCtor('input', { bubbles: true }));
    input.dispatchEvent(new InputEventCtor('change', { bubbles: true }));
    try {
      input.focus();
    } catch (_) {}
    try {
      var KeyboardCtor = ownerWin.KeyboardEvent || KeyboardEvent;
      input.dispatchEvent(new KeyboardCtor('keydown', { key: 'Enter', code: 'Enter', bubbles: true }));
      input.dispatchEvent(new KeyboardCtor('keyup', { key: 'Enter', code: 'Enter', bubbles: true }));
    } catch (_) {}
    try {
      input.blur();
    } catch (_) {}
  }

  var __linkPopover = null;
  var __linkEditorState = null;

  function ensureLinkPopover() {
    if (__linkPopover && __linkPopover.parentElement) return __linkPopover;

    // Build a new popover instead of reusing one an earlier run of this script left in
    // the page: its listeners came from that run's document, which a theme toggle or a
    // return to the builder reloads, and they stop working with it.
    var old = doc.querySelectorAll('.cvb-link-popover');
    for (var oi = 0; oi < old.length; oi++) old[oi].remove();

    var root = doc.createElement('div');
    root.className = 'cvb-link-popover';
    root.setAttribute('data-cvb-link-popover', '1');
    root.style.display = 'none';
    root.innerHTML = ''
      + '<div class="cvb-link-popover-title">Link URL</div>'
      + '<div class="cvb-link-popover-row">'
      +   '<input class="cvb-link-popover-input" type="text" placeholder="https://example.com" />'
      +   '<button type="button" class="cvb-link-popover-save" title="Save link">&#10003;</button>'
      + '</div>';
    doc.body.appendChild(root);
    __linkPopover = root;

    root.addEventListener('mousedown', function(ev) { ev.stopPropagation(); }, true);
    root.addEventListener('click', function(ev) { ev.stopPropagation(); }, true);

    var inputEl = root.querySelector('.cvb-link-popover-input');
    var saveBtn = root.querySelector('.cvb-link-popover-save');
    var commitFromBtn = function(ev) {
      if (ev) {
        ev.preventDefault();
        ev.stopPropagation();
      }
      commitLinkPopover();
    };
    saveBtn.addEventListener('pointerdown', commitFromBtn, true);
    saveBtn.addEventListener('mousedown', commitFromBtn, true);
    saveBtn.addEventListener('click', commitFromBtn, true);
    inputEl.addEventListener('keydown', function(ev) {
      if (ev.key === 'Enter') {
        ev.preventDefault();
        commitLinkPopover();
      } else if (ev.key === 'Escape') {
        ev.preventDefault();
        closeLinkPopover();
      }
    });

    return __linkPopover;
  }

  function closeLinkPopover() {
    if (!__linkPopover) return;
    __linkPopover.style.display = 'none';
    __linkPopover.classList.remove('cvb-link-popover-open');
    __linkEditorState = null;
  }

  function commitLinkPopover() {
    if (!__linkPopover || !__linkEditorState) return;
    var state = __linkEditorState;
    var inputEl = __linkPopover.querySelector('.cvb-link-popover-input');
    var nextUrl = inputEl ? String(inputEl.value || '').trim() : '';
    persistLinkUrlQuery(state.cf, nextUrl);
    closeLinkPopover();
    setInputValue(state.urlInput, nextUrl);
    w.setTimeout(function() {
      setInputValue(state.urlInput, nextUrl);
    }, 120);
    var linkKey = linkStateKeyForCf(state.cf);
    if (linkKey) {
      broadcast({ type: 'cv-rt-update', field: linkKey, value: nextUrl });
    }
    syncInlineLinkIcons();
  }

  function positionLinkPopover(anchorEl) {
    if (!__linkPopover) return;
    var anchor = anchorEl;
    if (!anchor || !anchor.isConnected) {
      if (__linkEditorState) {
        if (__linkEditorState.iconEl && __linkEditorState.iconEl.isConnected) anchor = __linkEditorState.iconEl;
        else if (__linkEditorState.displayInput && __linkEditorState.displayInput.isConnected) anchor = __linkEditorState.displayInput;
      }
    }
    if (!anchor) return;
    var rect = anchor.getBoundingClientRect();
    if ((!rect || (!rect.width && !rect.height)) && __linkEditorState && __linkEditorState.displayInput && __linkEditorState.displayInput.isConnected) {
      rect = __linkEditorState.displayInput.getBoundingClientRect();
    }
    if (!rect) return;
    var margin = 12;
    var popW = Math.min(360, Math.max(280, Math.floor(w.innerWidth - 24)));
    __linkPopover.style.width = popW + 'px';
    var left = Math.max(12, Math.min(rect.left - popW + rect.width, w.innerWidth - popW - 12));
    var top = rect.bottom + margin;
    __linkPopover.style.left = Math.round(left) + 'px';
    __linkPopover.style.top = Math.round(top) + 'px';
  }

  function openLinkEditor(cf, displayInput, iconEl) {
    var urlInput = getUrlInputFromField(cf);
    if (!urlInput) return;

    var currentUrl = String(urlInput.value || '').trim();
    var fallbackFromDisplay = looksLikeExplicitUrl(cf, displayInput ? displayInput.value : '') ? String(displayInput.value || '').trim() : '';
    var seed = currentUrl || fallbackFromDisplay;

    var pop = ensureLinkPopover();
    var inputEl = pop.querySelector('.cvb-link-popover-input');
    if (!inputEl) return;

    __linkEditorState = { cf: cf, urlInput: urlInput, displayInput: displayInput, iconEl: iconEl };
    inputEl.value = seed;
    positionLinkPopover(iconEl || displayInput);
    pop.style.display = 'block';
    pop.classList.add('cvb-link-popover-open');
    w.setTimeout(function() {
      inputEl.focus();
      inputEl.select();
    }, 0);
  }

  function attachInlineLinkIcon(cf, keySuffix) {
    var host = doc.querySelector('.st-key-' + keySuffix);
    if (!host) return;
    var wrap = host.querySelector('div[data-baseweb="input"]');
    var input = host.querySelector('input');
    if (!wrap || !input) return;
    if (!wrap.style.position) wrap.style.position = 'relative';

    var icon = wrap.querySelector('.cvb-inline-link-js');
    if (!icon) {
      icon = doc.createElement('button');
      icon.type = 'button';
      icon.className = 'cvb-inline-link cvb-inline-link-js';
      icon.setAttribute('title', 'Set link URL');
      wrap.appendChild(icon);
    }
    icon.innerHTML = '&#128279;';
    if (!icon.__cvbBound) {
      icon.__cvbBound = true;
      icon.addEventListener('click', function(ev) {
        ev.preventDefault();
        ev.stopPropagation();
        openLinkEditor(cf, input, icon);
      });
    }

    var urlInput = getUrlInputFromField(cf);
    var hasUrl = !!(urlInput && String(urlInput.value || '').trim());
    icon.classList.toggle('cvb-inline-link-active', hasUrl);
  }

  function syncInlineLinkIcons() {
    attachInlineLinkIcon('linkedin', 'cvb-link-field-linkedin');
    attachInlineLinkIcon('website', 'cvb-link-field-website');
    attachInlineLinkIcon('github', 'cvb-link-field-github');

    var projectHosts = doc.querySelectorAll('[class*="st-key-cvb-link-field-proj-"]');
    for (var i = 0; i < projectHosts.length; i++) {
      var classes = String(projectHosts[i].className || '').split(/\\s+/);
      for (var ci = 0; ci < classes.length; ci++) {
        var cls = classes[ci];
        if (!cls || cls.indexOf('st-key-cvb-link-field-proj-') !== 0) continue;
        var keySuffix = cls.slice(7);
        var cf = keySuffix.replace('cvb-link-field-', '');
        attachInlineLinkIcon(cf, keySuffix);
      }
    }

    var certHosts = doc.querySelectorAll('[class*="st-key-cvb-link-field-cert-"]');
    for (var j = 0; j < certHosts.length; j++) {
      var classes2 = String(certHosts[j].className || '').split(/\\s+/);
      for (var cj = 0; cj < classes2.length; cj++) {
        var cls2 = classes2[cj];
        if (!cls2 || cls2.indexOf('st-key-cvb-link-field-cert-') !== 0) continue;
        var keySuffix2 = cls2.slice(7);
        var cf2 = keySuffix2.replace('cvb-link-field-', '');
        attachInlineLinkIcon(cf2, keySuffix2);
      }
    }
  }

  function setupLinkPopoverDismiss() {
    // Replace the listeners on every run, as Reset does: a reloaded document leaves the
    // previous run's listeners dead, so binding once per page stopped working.
    var KEY = '__cvb_link_popover_dismiss__';
    var prev = doc[KEY];
    if (prev && typeof prev === 'object') {
      doc.removeEventListener('mousedown', prev.dismiss, true);
      doc.removeEventListener('touchstart', prev.dismiss, true);
      doc.removeEventListener('keydown', prev.keydown, true);
      w.removeEventListener('resize', prev.resize);
    }
    var dismiss = function(ev) {
      if (!__linkPopover || __linkPopover.style.display === 'none') return;
      var t = ev.target;
      if (t && (__linkPopover.contains(t) || t.closest('.cvb-inline-link'))) return;
      closeLinkPopover();
    };
    var keydown = function(ev) {
      if (ev.key === 'Escape') closeLinkPopover();
    };
    var resize = function() {
      if (!__linkPopover || __linkPopover.style.display === 'none') return;
      if (__linkEditorState && (__linkEditorState.iconEl || __linkEditorState.displayInput)) {
        positionLinkPopover(__linkEditorState.iconEl || __linkEditorState.displayInput);
      }
    };
    doc.addEventListener('mousedown', dismiss, true);
    doc.addEventListener('touchstart', dismiss, true);
    doc.addEventListener('keydown', keydown, true);
    w.addEventListener('resize', resize);
    doc[KEY] = { dismiss: dismiss, keydown: keydown, resize: resize };
  }

  function hasAnyMiddleInputValue(middleEl) {
    if (!middleEl) return false;
    var nodes = middleEl.querySelectorAll('input, textarea, select');
    for (var i = 0; i < nodes.length; i++) {
      var n = nodes[i];
      if (!n) continue;
      var t = String(n.type || '').toLowerCase();
      if (t === 'hidden' || t === 'button' || t === 'submit' || t === 'reset') continue;
      if (String(n.value || '').trim().length > 0) return true;
    }
    return false;
  }

  function broadcastAllMiddleFields() {
    var middle = doc.querySelector('.st-key-cvb-middle-scroll-native');
    if (!middle) return;
    var nodes = middle.querySelectorAll('input, textarea, select');
    for (var i = 0; i < nodes.length; i++) {
      var input = nodes[i];
      if (!input) continue;
      var t = String(input.type || '').toLowerCase();
      if (t === 'hidden' || t === 'button' || t === 'submit' || t === 'reset') continue;
      var c = input.closest('[data-testid="stTextInput"], [data-testid="stTextArea"], [data-testid="stSelectbox"], [data-testid="stNumberInput"]')
        || input.closest('[class*="st-key-"]');
      var lt = getLabelText(c || null, input);
      var widgetKey = getWidgetKey(c || input) || getWidgetKey(input) || '';
      if (!lt && widgetKey) lt = widgetKey;

      if (widgetKey) {
        var vWidget = String(input.value || '');
        broadcast({ type: 'cv-rt-widget', key: widgetKey, label: lt || widgetKey, value: vWidget });
      }

      var field = fieldFor(widgetKey, lt);
      if (field) {
        var vField = String(input.value || '');
        broadcast({ type: 'cv-rt-update', field: field, value: vField });
      }
    }
  }

  function handleInput(e) {
    var input = e.target;
    if (!input) return;
    syncInlineLinkIcons();
    var tag = input.tagName;
    if (tag !== 'INPUT' && tag !== 'TEXTAREA' && tag !== 'SELECT') return;
    var middle = doc.querySelector('.st-key-cvb-middle-scroll-native');
    if (!middle || !middle.contains(input)) return;
    var c = input.closest('[data-testid="stTextInput"], [data-testid="stTextArea"], [data-testid="stSelectbox"], [data-testid="stNumberInput"]')
      || input.closest('[class*="st-key-"]');
    var lt = getLabelText(c || null, input);
    var widgetKey = getWidgetKey(c || input) || getWidgetKey(input) || '';
    if (!lt && widgetKey) lt = widgetKey;
    if (!lt && !widgetKey) {
      syncAllPersonalFields();
      return;
    }
    // Enter user-mode once we have a resolvable source field, so the first
    // keystroke switches to user-only formatting immediately.
    broadcast({ type: 'cv-rt-user-mode' });
    var field = fieldFor(widgetKey, lt);
    if (widgetKey) {
      var widgetVal = String(input.value || '');
      broadcast({ type: 'cv-rt-widget', key: widgetKey, label: lt, value: widgetVal });
    }
    if (field) {
      var fieldVal = String(input.value || '');
      broadcast({ type: 'cv-rt-update', field: field, value: fieldVal });
    }
    syncAllPersonalFields();
    scheduleFullRealtimeSync();
  }

  function handleClick(e) {
    var t = e.target;
    if (!t) return;
    var middle = doc.querySelector('.st-key-cvb-middle-scroll-native');
    if (!middle || !middle.contains(t)) return;
    if (!t.closest('button, [role="button"]')) return;
    // Non-input button clicks should not force user-mode; doing so can clear
    // the preview before a usable field payload is emitted.
    syncInlineLinkIcons();
    scheduleFullRealtimeSync();
  }

  var __rtFullSyncTimer = null;
  function scheduleFullRealtimeSync() {
    if (__rtFullSyncTimer) clearTimeout(__rtFullSyncTimer);
    __rtFullSyncTimer = setTimeout(function() {
      broadcastAllMiddleFields();
      __rtFullSyncTimer = null;
    }, 40);
  }

  var KEY_INPUT = '__excalcv_rt_input__';
  var KEY_CLICK = '__excalcv_rt_click__';
  if (doc[KEY_INPUT]) {
    doc.removeEventListener('input', doc[KEY_INPUT], true);
    doc.removeEventListener('change', doc[KEY_INPUT], true);
  }
  if (doc[KEY_CLICK]) doc.removeEventListener('click', doc[KEY_CLICK], true);
  doc[KEY_INPUT] = handleInput;
  doc[KEY_CLICK] = handleClick;
  doc.addEventListener('input', handleInput, true);
  doc.addEventListener('change', handleInput, true);
  doc.addEventListener('click', handleClick, true);

  function bootstrapSync() {
    var CARD = '.st-key-cvb-middle-scroll-native';
    var middle = doc.querySelector(CARD);
    if (!middle) return;
    if (!hasAnyMiddleInputValue(middle) && !hasAnyPersonalInput()) return;
    syncAllPersonalFields();
    broadcastAllMiddleFields();
  }

  [80, 220, 420, 900, 1500, 2500].forEach(function(ms) {
    setTimeout(bootstrapSync, ms);
    setTimeout(syncInlineLinkIcons, ms);
  });
  setupLinkPopoverDismiss();
})();
</script>""",
        height=0,
    )


def _inject_sections_relay_js() -> None:
    """Relay postMessage events from the section-list iframe to hidden Streamlit buttons.

    The section-list iframe (components.html) posts:
      {type:'cvb-eye-toggle', sectionId:'education'}   — user clicked an eye button
      {type:'cvb-drag-end',   order:['education',...]}  — user finished a drag

    This relay (also a components.html, height=0) runs its script in the parent-page
    context, so it can freely access window.parent.document and click hidden buttons.
    """
    components.html(
        """<script>
(function() {
  var w = window.parent && window.parent !== window ? window.parent : window;
  var doc = w.document;

  function findBtn(classFragment) {
    var root = doc.querySelector('.st-key-cvb-hidden-buttons');
    if (root) {
      var scoped = root.querySelector('[class*="' + classFragment + '"] button');
      if (scoped) return scoped;
    }
    return doc.querySelector('[class*="' + classFragment + '"] button') || null;
  }

  function postToPreview(msg) {
    var iframes = doc.querySelectorAll('iframe');
    for (var i = 0; i < iframes.length; i++) {
      try { iframes[i].contentWindow.postMessage(msg, '*'); } catch(e) {}
    }
  }

  function clickWithInputCommit(btn) {
    if (!btn) return;
    try {
      var ae = doc.activeElement;
      if (ae && (ae.tagName === 'INPUT' || ae.tagName === 'TEXTAREA')) {
        try { ae.dispatchEvent(new Event('input', { bubbles: true })); } catch(e) {}
        try { ae.dispatchEvent(new Event('change', { bubbles: true })); } catch(e) {}
        try { ae.blur(); } catch(e) {}
      }
    } catch(e) {}
    setTimeout(function() {
      try { btn.click(); } catch(e) {}
    }, 40);
  }

  var KEY = '__cvb_sections_relay__';
  try { if (w[KEY]) w.removeEventListener('message', w[KEY]); } catch(e) {}

  w[KEY] = function(ev) {
    if (!ev.data || typeof ev.data !== 'object') return;

    if (ev.data.type === 'cvb-eye-toggle') {
      var sid = String(ev.data.sectionId || '');
      if (!sid) return;
      var btn = findBtn('st-key-cvb_eye_' + sid);
      if (!btn) btn = findBtn('st-key-cvb-eye-' + sid.replace(/_/g, '-'));
      clickWithInputCommit(btn);
    }

    if (ev.data.type === 'cvb-drag-end') {
      var movedId = String(ev.data.movedId || '');
      var newPos  = Number(ev.data.newPos);
      if (!movedId) return;
      if (!Number.isFinite(newPos) || newPos < 0) return;
      var btn = findBtn('st-key-cvb_pos_' + movedId + '_' + newPos);
      if (!btn) btn = findBtn('st-key-cvb-pos-' + movedId.replace(/_/g,'-') + '-' + newPos);
      clickWithInputCommit(btn);
    }

    if (ev.data.type === 'cvb-tpl-select') {
      var tpl = String(ev.data.tpl || '');
      if (!tpl) return;
      var btn = findBtn('st-key-cvb_tpl_' + tpl);
      if (!btn) btn = findBtn('st-key-cvb-tpl-' + tpl);
      clickWithInputCommit(btn);
    }

    if (ev.data.type === 'cvb-acc-select') {
      var idx = String(ev.data.idx || '0');
      var btn = findBtn('st-key-cvb_acc_' + idx);
      if (!btn) btn = findBtn('st-key-cvb-acc-' + idx);
      clickWithInputCommit(btn);
    }

    if (ev.data.type === 'cvb-scale-select') {
      var val = String(ev.data.val || '100');
      var btn = findBtn('st-key-cvb_scale_' + val);
      if (!btn) btn = findBtn('st-key-cvb-scale-' + val);
      clickWithInputCommit(btn);
    }

    if (ev.data.type === 'cvb-icons-toggle') {
      postToPreview({ type: 'cv-rt-icons-toggle', on: !!ev.data.on });
      var btn = findBtn('st-key-cvb_icons_toggle');
      if (!btn) btn = findBtn('st-key-cvb-icons-toggle');
      clickWithInputCommit(btn);
    }

    if (ev.data.type === 'cvb-lh-select') {
      var val = String(ev.data.val || '14');
      var btn = findBtn('st-key-cvb_lh_' + val);
      if (!btn) btn = findBtn('st-key-cvb-lh-' + val);
      clickWithInputCommit(btn);
    }

    if (ev.data.type === 'cvb-es-select') {
      var val = String(ev.data.val || '8');
      var btn = findBtn('st-key-cvb_es_' + val);
      if (!btn) btn = findBtn('st-key-cvb-es-' + val);
      clickWithInputCommit(btn);
    }

    if (ev.data.type === 'cvb-zoom-toolbar') {
      var action = String(ev.data.action || '');
      var btn = null;
      if (action === 'out') {
        btn = findBtn('st-key-cvb_zoom_out_relay');
        if (!btn) btn = findBtn('st-key-cvb-zoom-out-relay');
      } else if (action === 'in') {
        btn = findBtn('st-key-cvb_zoom_in_relay');
        if (!btn) btn = findBtn('st-key-cvb-zoom-in-relay');
      } else if (action === 'reset') {
        btn = findBtn('st-key-cvb_zoom_reset_relay');
        if (!btn) btn = findBtn('st-key-cvb-zoom-reset-relay');
      }
      clickWithInputCommit(btn);
    }

  };

  w.addEventListener('message', w[KEY]);
})();
</script>""",
        height=0,
    )


def _inject_middle_section_exact_css(is_dark: bool = False) -> None:
    """Final high-specificity middle-panel card overrides for CVReviewer parity."""
    st.markdown(
        """
<style>
.st-key-cvb-middle-scroll-native .st-key-cvb-section-personal,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-summary,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-experience,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-education,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-skills,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-projects,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-languages,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-certifications,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-interests {
  border: 1px solid #d3dce8 !important;
  border-radius: 14px !important;
  background: #ffffff !important;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.05) !important;
  overflow: hidden !important;
  margin: 0 0 12px !important;
}
.st-key-cvb-middle-scroll-native .st-key-cvb-section-header-personal,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-header-summary,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-header-experience,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-header-education,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-header-skills,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-header-projects,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-header-languages,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-header-certifications,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-header-interests {
  background: #f7f9fc !important;
  border-bottom: 1px solid #e2e8f0 !important;
  padding: 12px 16px !important;
  min-height: 64.8px !important;
  box-sizing: border-box !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-header-"] [data-testid="stHorizontalBlock"] {
  min-height: 100% !important;
  align-items: center !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-header-"] .stMarkdown p {
  margin: 0 !important;
  color: #0f172a !important;
  font-size: 15px !important;
  font-weight: 700 !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-header-"] .stMarkdown [data-testid="stIconMaterial"] {
  color: #0b63ce !important;
}

.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_add_"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_add_"] [data-testid="stButton"] > button {
  all: unset !important;
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  gap: 4px !important;
  min-height: 24px !important;
  height: 24px !important;
  max-height: 24px !important;
  border-radius: 999px !important;
  padding: 4px 10px !important;
  border: none !important;
  background: rgba(0,89,179,0.10) !important;
  color: #0059b3 !important;
  font-size: 12px !important;
  font-weight: 500 !important;
  line-height: 1 !important;
  box-shadow: inset 0 0 0 1px rgba(0,89,179,0.20) !important;
  cursor: pointer !important;
  white-space: nowrap !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_add_"] button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_add_"] [data-testid="stButton"] > button:hover {
  background: rgba(0,89,179,0.15) !important;
  box-shadow: inset 0 0 0 1px rgba(0,89,179,0.20) !important;
  color: #0059b3 !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_add_"] button [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_add_"] [data-testid="stButton"] > button [data-testid="stIconMaterial"] {
  font-size: 14px !important;
  line-height: 1 !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_add_"] button > div,
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_add_"] button p,
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_add_"] button span,
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_add_"] [data-testid="stButton"] > button > div,
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_add_"] [data-testid="stButton"] > button p,
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_add_"] [data-testid="stButton"] > button span {
  background: transparent !important;
  background-color: transparent !important;
  box-shadow: none !important;
  border: 0 !important;
  margin: 0 !important;
  padding: 0 !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_add_"] button p,
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_add_"] [data-testid="stButton"] > button p {
  line-height: 1 !important;
  display: inline-flex !important;
  align-items: center !important;
  gap: 4px !important;
}

.st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-chevron-"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-chevron-"] > div,
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-chevron-"] [data-testid="stElementContainer"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-chevron-"] [data-testid="stVerticalBlock"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-chevron-"] [data-testid="stVerticalBlockBorderWrapper"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-chevron-"] [data-testid="stButton"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_toggle_"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_toggle_"] > div,
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_toggle_"] [data-testid="stElementContainer"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_toggle_"] [data-testid="stVerticalBlock"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_toggle_"] [data-testid="stVerticalBlockBorderWrapper"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_toggle_"] [data-testid="stButton"] {
  background: transparent !important;
  background-color: transparent !important;
  border: 0 !important;
  box-shadow: none !important;
  padding: 0 !important;
  margin: 0 !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-chevron-"] [data-testid="stButton"] > button,
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_toggle_"] [data-testid="stButton"] > button,
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-chevron-"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_toggle_"] button {
  all: unset !important;
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  width: 24px !important;
  min-width: 24px !important;
  max-width: 24px !important;
  height: 24px !important;
  min-height: 24px !important;
  max-height: 24px !important;
  padding: 4px !important;
  border-radius: 8px !important;
  border: 0 !important;
  background: transparent !important;
  background-color: transparent !important;
  box-shadow: none !important;
  color: #94a3b8 !important;
  cursor: pointer !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-chevron-"] [data-testid="stButton"] > button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_toggle_"] [data-testid="stButton"] > button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-chevron-"] button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_toggle_"] button:hover {
  background: rgba(37, 99, 235, 0.14) !important;
  border: 0 !important;
  color: #bfdbfe !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-chevron-"] [data-testid="stButton"] > button [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_toggle_"] [data-testid="stButton"] > button [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-chevron-"] button [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_toggle_"] button [data-testid="stIconMaterial"] {
  font-size: 16px !important;
  line-height: 1 !important;
  margin: 0 !important;
  padding: 0 !important;
}

/* Final force-override for header action buttons:
   Streamlit can emit either underscore or hyphen key classes and nested wrappers.
   This block neutralizes any remaining default button tile/skin. */
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_add_"] button,
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-add-"] button,
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_add_"] [data-testid="stButton"] > button,
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-add-"] [data-testid="stButton"] > button {
  all: unset !important;
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  gap: 4px !important;
  height: 24px !important;
  min-height: 24px !important;
  max-height: 24px !important;
  border-radius: 999px !important;
  padding: 4px 10px !important;
  background: rgba(0,89,179,0.10) !important;
  box-shadow: inset 0 0 0 1px rgba(0,89,179,0.20) !important;
  color: #0059b3 !important;
  font-size: 12px !important;
  font-weight: 500 !important;
  line-height: 1 !important;
  white-space: nowrap !important;
  cursor: pointer !important;
}
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_add_"] button:hover,
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-add-"] button:hover,
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_add_"] [data-testid="stButton"] > button:hover,
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-add-"] [data-testid="stButton"] > button:hover {
  background: rgba(0,89,179,0.15) !important;
  box-shadow: inset 0 0 0 1px rgba(0,89,179,0.20) !important;
  color: #0059b3 !important;
}
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_add_"] button *,
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-add-"] button *,
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_add_"] [data-testid="stButton"] > button *,
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-add-"] [data-testid="stButton"] > button * {
  background: transparent !important;
  background-color: transparent !important;
  box-shadow: none !important;
  border: 0 !important;
  color: #0059b3 !important;
  margin: 0 !important;
  padding: 0 !important;
}
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_add_"] button [data-testid="stIconMaterial"],
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-add-"] button [data-testid="stIconMaterial"] {
  font-size: 14px !important;
  line-height: 1 !important;
}

.st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-content-"] {
  background: #ffffff !important;
  padding: 14px 18px 18px !important;
}
.st-key-cvb-middle-scroll-native .st-key-cvb-section-content-summary textarea {
  min-height: 94px !important;
}
.cvb-summary-counter {
  text-align: right;
  color: #7a889b;
  font-size: 14px;
  line-height: 1.2;
  margin-top: 6px;
}
.cvb-date-field-label {
  font-size: 13px;
  font-weight: 500;
  color: #64748b;
  line-height: 1.25;
  /* top: 22px so the date label sits at the same vertical position as
     Streamlit's text_input labels in the sibling row above. Streamlit's
     auto-generated emotion-cache wrapper around stMarkdown applies a
     negative margin-bottom (≈-16px) — we add extra top margin here to
     compensate and push the date row down so it lines up visually with
     the natural sibling spacing of plain text_input rows. */
  margin: 22px 0 11px;
  padding-left: 1px;
  display: block;
}
.st-key-cvb-middle-scroll-native [data-testid="stPopover"] {
  display: block !important;
  margin: 0 !important;
}
.st-key-cvb-middle-scroll-native [data-testid="stPopover"] > button {
  display: flex !important;
  width: 100% !important;
  min-height: 42px !important;
  height: 42px !important;
  justify-content: flex-start !important;
  border: 1px solid #dbe4ee !important;
  border-radius: 10px !important;
  background: #fbfcfe !important;
  color: #0f172a !important;
  font-size: 14px !important;
  font-weight: 500 !important;
  padding: 0 12px !important;
  box-shadow: none !important;
}
.st-key-cvb-middle-scroll-native [data-testid="stPopover"] > button:hover {
  border-color: #c9d7e8 !important;
  background: #ffffff !important;
}
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] {
  min-width: 472px !important;
  max-width: 472px !important;
  width: 472px !important;
  border-radius: 14px !important;
  padding: 12px !important;
  box-sizing: border-box !important;
}
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] > [data-testid="stVerticalBlock"] {
  gap: 10px !important;
  row-gap: 10px !important;
}
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] [data-testid="stHorizontalBlock"] {
  align-items: start !important;
  column-gap: 8px !important;
}
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] [data-testid="stHorizontalBlock"] > [data-testid="column"]:first-child {
  min-width: 184px !important;
  max-width: 184px !important;
  flex: 0 0 184px !important;
}
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] [data-testid="stHorizontalBlock"] > [data-testid="column"]:last-child {
  min-width: 236px !important;
  max-width: 236px !important;
  flex: 0 0 236px !important;
}
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] [data-testid="stButton"] > button {
  min-height: 36px !important;
  height: 36px !important;
  padding: 0 9px !important;
  border-radius: 12px !important;
  font-size: 16px !important;
  font-weight: 500 !important;
  line-height: 1 !important;
  white-space: nowrap !important;
  word-break: normal !important;
  overflow-wrap: normal !important;
  font-variant-numeric: tabular-nums !important;
  font-feature-settings: "tnum" 1 !important;
}
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] [data-testid="stButton"] > button p,
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] [data-testid="stButton"] > button span {
  margin: 0 !important;
  line-height: 1 !important;
  white-space: nowrap !important;
  word-break: normal !important;
  overflow-wrap: normal !important;
}
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] [class*="__y_"] [data-testid="stButton"] > button {
  width: 100% !important;
  min-width: 0 !important;
  max-width: none !important;
  min-height: 36px !important;
  height: 36px !important;
  max-height: 36px !important;
  padding: 0 8px !important;
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  writing-mode: horizontal-tb !important;
  text-orientation: mixed !important;
  white-space: nowrap !important;
  word-break: keep-all !important;
  overflow-wrap: normal !important;
  letter-spacing: 0 !important;
}
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] [class*="__y_"] [data-testid="stButton"] > button *,
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] [class*="__y_"] [data-testid="stButton"] > button p,
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] [class*="__y_"] [data-testid="stButton"] > button span,
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] [class*="__y_"] [data-testid="stButton"] > button div {
  writing-mode: horizontal-tb !important;
  text-orientation: mixed !important;
  white-space: nowrap !important;
  word-break: keep-all !important;
  overflow-wrap: normal !important;
  line-height: 1 !important;
  letter-spacing: 0 !important;
  display: inline !important;
}
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] [class*="st-key-cvb-date-year-scroll-"] {
  max-height: 200px !important;
  overflow-y: auto !important;
  overflow-x: hidden !important;
  padding-right: 8px !important;
}
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] [class*="st-key-cvb-date-year-scroll-"] [data-testid="stVerticalBlock"] {
  max-height: none !important;
  overflow-y: auto !important;
  overflow-x: hidden !important;
  padding-right: 2px !important;
}
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] [class*="st-key-cvb-date-year-scroll-"]::-webkit-scrollbar,
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] [class*="st-key-cvb-date-year-scroll-"] [data-testid="stVerticalBlock"]::-webkit-scrollbar {
  width: 6px !important;
}
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] [class*="st-key-cvb-date-year-scroll-"]::-webkit-scrollbar-thumb,
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] [class*="st-key-cvb-date-year-scroll-"] [data-testid="stVerticalBlock"]::-webkit-scrollbar-thumb {
  background: #c9d7e8 !important;
  border-radius: 999px !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-exp-date-start-"] [data-testid="stVerticalBlock"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-exp-date-end-"] [data-testid="stVerticalBlock"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-edu-date-start-"] [data-testid="stVerticalBlock"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-edu-date-end-"] [data-testid="stVerticalBlock"] {
  gap: 4px !important;
  row-gap: 4px !important;
}
/* Date rows (Work Experience / Education) — the outer cvb-*-date-row wrapper
   was removed in Python so the start/end columns render as direct siblings
   of the Job Title / Institution rows. The date label inside each column
   carries explicit margin-top via .cvb-date-field-label so it sits at the
   same vertical baseline as Streamlit's text_input labels in sibling rows.

   ROOT CAUSE FOUND VIA DEVTOOLS: Streamlit auto-generates a wrapper div
   (class="st-emotion-cache-<hash>") inside stMarkdown that ships with
   `margin: 0 0 -16px` — a negative bottom margin that pulls the popover
   button up toward the label, AND collapses with the label's margin-top
   to swallow the breathing space above the row. We override that wrapper
   with high specificity. The selector chain reaches (0,5,0) so it beats
   Streamlit's default rule for the emotion-cache class. */
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [data-testid="stElementContainer"]:has(.cvb-date-field-label) [data-testid="stMarkdown"],
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [data-testid="stElementContainer"]:has(.cvb-date-field-label) [data-testid="stMarkdown"] > div,
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [data-testid="stMarkdown"]:has(.cvb-date-field-label),
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [data-testid="stMarkdown"]:has(.cvb-date-field-label) > div,
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [data-testid="stMarkdown"]:has(.cvb-date-field-label) > [class*="st-emotion-cache-"] {
  margin: 0 !important;
  margin-top: 0 !important;
  margin-bottom: 0 !important;
}

.st-key-cvb-middle-scroll-native [class*="st-key-cvb-personal-inner-card"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-summary-inner-card"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-exp-item-"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-edu-item-"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-skill-item-"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-proj-item-"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-lang-item-"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-cert-item-"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-int-item-"] {
  border: 1px solid #d3deec !important;
  border-radius: 12px !important;
  background: #ffffff !important;
  padding: 12px 14px 14px !important;
  margin: 8px 0 8px !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-summary-inner-card"] {
  margin-top: 2px !important;
}
/* Skills rows should be a single-line input row (no extra outer card box). */
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-skill-item-"] {
  border: 0 !important;
  border-radius: 0 !important;
  background: transparent !important;
  box-shadow: none !important;
  padding: 0 !important;
  margin: 10px 0 !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-skill-item-"] [data-testid="stHorizontalBlock"] {
  align-items: center !important;
  gap: 10px !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-skill-item-"] div[data-baseweb="input"] {
  border-radius: 12px !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-dup_exp_"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-dup_exp_"] [data-testid="stButton"] > button {
  all: unset !important;
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  height: 28px !important;
  min-height: 28px !important;
  max-height: 28px !important;
  width: auto !important;
  min-width: auto !important;
  padding: 6px !important;
  border-radius: 6px !important;
  background: transparent !important;
  box-shadow: none !important;
  border: 0 !important;
  color: #475569 !important;
  font-size: 12px !important;
  font-weight: 600 !important;
  line-height: 1 !important;
  white-space: nowrap !important;
  cursor: pointer !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-dup_exp_"] button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-dup_exp_"] [data-testid="stButton"] > button:hover {
  background: rgba(0,89,179,0.14) !important;
  color: #0059b3 !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-dup_exp_"] button *,
.st-key-cvb-middle-scroll-native [class*="st-key-dup_exp_"] [data-testid="stButton"] > button * {
  background: transparent !important;
  box-shadow: none !important;
  border: 0 !important;
  color: inherit !important;
  margin: 0 !important;
  padding: 0 !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-exp-"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-edu-"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-skill-"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"] [data-testid="stButton"] > button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-exp-"] [data-testid="stButton"] > button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"] [data-testid="stButton"] > button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-edu-"] [data-testid="stButton"] > button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"] [data-testid="stButton"] > button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-skill-"] [data-testid="stButton"] > button {
  all: unset !important;
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  width: 28px !important;
  min-width: 28px !important;
  max-width: 28px !important;
  height: 28px !important;
  min-height: 28px !important;
  max-height: 28px !important;
  padding: 0 !important;
  border-radius: 6px !important;
  background: transparent !important;
  box-shadow: none !important;
  border: 0 !important;
  color: #65758b !important;
  cursor: pointer !important;
  transition: background-color .12s ease, color .12s ease !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"] button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-exp-"] button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"] button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-edu-"] button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"] button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-skill-"] button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"] [data-testid="stButton"] > button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-exp-"] [data-testid="stButton"] > button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"] [data-testid="stButton"] > button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-edu-"] [data-testid="stButton"] > button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"] [data-testid="stButton"] > button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-skill-"] [data-testid="stButton"] > button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"] [data-testid="stButton"]:hover > button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-exp-"] [data-testid="stButton"]:hover > button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"] [data-testid="stButton"]:hover > button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-edu-"] [data-testid="stButton"]:hover > button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"] [data-testid="stButton"]:hover > button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-skill-"] [data-testid="stButton"]:hover > button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"]:hover [data-testid="stButton"] > button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-exp-"]:hover [data-testid="stButton"] > button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"]:hover [data-testid="stButton"] > button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-edu-"]:hover [data-testid="stButton"] > button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"]:hover [data-testid="stButton"] > button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-skill-"]:hover [data-testid="stButton"] > button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"] button:focus-visible,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-exp-"] button:focus-visible,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"] button:focus-visible,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-edu-"] button:focus-visible,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"] button:focus-visible,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-skill-"] button:focus-visible {
  background: rgba(239, 68, 68, 0.18) !important;
  box-shadow: inset 0 0 0 1px rgba(239, 68, 68, 0.26) !important;
  color: #ef4444 !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"] button *,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-exp-"] button *,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"] button *,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-edu-"] button *,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"] button *,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-skill-"] button *,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"] [data-testid="stButton"] > button *,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-exp-"] [data-testid="stButton"] > button *,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"] [data-testid="stButton"] > button *,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-edu-"] [data-testid="stButton"] > button *,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"] [data-testid="stButton"] > button *,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-skill-"] [data-testid="stButton"] > button * {
  background: transparent !important;
  box-shadow: none !important;
  border: 0 !important;
  color: inherit !important;
  margin: 0 !important;
  padding: 0 !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"] button [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem-exp-"] button [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"] button [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem-edu-"] button [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"] button [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem-skill-"] button [data-testid="stIconMaterial"] {
  color: #475569 !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"] button:hover [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem-exp-"] button:hover [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"] button:hover [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem-edu-"] button:hover [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"] button:hover [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem-skill-"] button:hover [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"] [data-testid="stButton"]:hover > button [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem-exp-"] [data-testid="stButton"]:hover > button [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"] [data-testid="stButton"]:hover > button [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem-edu-"] [data-testid="stButton"]:hover > button [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"] [data-testid="stButton"]:hover > button [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem-skill-"] [data-testid="stButton"]:hover > button [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"]:hover [data-testid="stButton"] > button [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem-exp-"]:hover [data-testid="stButton"] > button [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"]:hover [data-testid="stButton"] > button [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem-edu-"]:hover [data-testid="stButton"] > button [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"]:hover [data-testid="stButton"] > button [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem-skill-"]:hover [data-testid="stButton"] > button [data-testid="stIconMaterial"] {
  color: #ef4444 !important;
}
/* Match Work Experience delete style for project/language/certification card deletes too. */
.st-key-cvb-middle-scroll-native [class*="st-key-rem_proj_"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_lang_"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_cert_"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_proj_"] [data-testid="stButton"] > button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_lang_"] [data-testid="stButton"] > button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_cert_"] [data-testid="stButton"] > button {
  all: unset !important;
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  width: 28px !important;
  min-width: 28px !important;
  max-width: 28px !important;
  height: 28px !important;
  min-height: 28px !important;
  max-height: 28px !important;
  padding: 0 !important;
  border-radius: 6px !important;
  background: transparent !important;
  box-shadow: none !important;
  border: 0 !important;
  color: #65758b !important;
  cursor: pointer !important;
  transition: background-color .12s ease, color .12s ease !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-rem_proj_"] button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_lang_"] button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_cert_"] button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_proj_"] [data-testid="stButton"] > button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_lang_"] [data-testid="stButton"] > button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_cert_"] [data-testid="stButton"] > button:hover {
  background: rgba(239, 68, 68, 0.18) !important;
  box-shadow: inset 0 0 0 1px rgba(239, 68, 68, 0.26) !important;
  color: #ef4444 !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-rem_proj_"] button [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem_lang_"] button [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem_cert_"] button [data-testid="stIconMaterial"] {
  color: #475569 !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-rem_proj_"] button:hover [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem_lang_"] button:hover [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem_cert_"] button:hover [data-testid="stIconMaterial"] {
  color: #ef4444 !important;
}
/* Row visibility eye buttons (hide from preview without deleting data). */
.st-key-cvb-middle-scroll-native [class*="st-key-vis_exp_"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_edu_"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_skill_"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_proj_"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_lang_"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_cert_"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_exp_"] [data-testid="stButton"] > button,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_edu_"] [data-testid="stButton"] > button,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_skill_"] [data-testid="stButton"] > button,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_proj_"] [data-testid="stButton"] > button,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_lang_"] [data-testid="stButton"] > button,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_cert_"] [data-testid="stButton"] > button {
  all: unset !important;
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  width: 28px !important;
  min-width: 28px !important;
  max-width: 28px !important;
  height: 28px !important;
  min-height: 28px !important;
  max-height: 28px !important;
  padding: 0 !important;
  border-radius: 6px !important;
  background: transparent !important;
  box-shadow: none !important;
  border: 0 !important;
  color: #65758b !important;
  cursor: pointer !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-vis_exp_"] button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_edu_"] button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_skill_"] button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_proj_"] button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_lang_"] button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_cert_"] button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_exp_"] [data-testid="stButton"] > button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_edu_"] [data-testid="stButton"] > button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_skill_"] [data-testid="stButton"] > button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_proj_"] [data-testid="stButton"] > button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_lang_"] [data-testid="stButton"] > button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_cert_"] [data-testid="stButton"] > button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_exp_"] button:focus-visible,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_edu_"] button:focus-visible,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_skill_"] button:focus-visible,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_proj_"] button:focus-visible,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_lang_"] button:focus-visible,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_cert_"] button:focus-visible,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_exp_"] [data-testid="stButton"] > button:focus-visible,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_edu_"] [data-testid="stButton"] > button:focus-visible,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_skill_"] [data-testid="stButton"] > button:focus-visible,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_proj_"] [data-testid="stButton"] > button:focus-visible,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_lang_"] [data-testid="stButton"] > button:focus-visible,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_cert_"] [data-testid="stButton"] > button:focus-visible {
  background: rgba(250, 204, 21, 0.18) !important;
  border: 0 !important;
  color: #fde047 !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-vis_exp_"] button:hover *,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_edu_"] button:hover *,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_skill_"] button:hover *,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_proj_"] button:hover *,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_lang_"] button:hover *,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_cert_"] button:hover *,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_exp_"] [data-testid="stButton"] > button:hover *,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_edu_"] [data-testid="stButton"] > button:hover *,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_skill_"] [data-testid="stButton"] > button:hover *,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_proj_"] [data-testid="stButton"] > button:hover *,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_lang_"] [data-testid="stButton"] > button:hover *,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_cert_"] [data-testid="stButton"] > button:hover *,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_exp_"] button:focus-visible *,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_edu_"] button:focus-visible *,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_skill_"] button:focus-visible *,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_proj_"] button:focus-visible *,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_lang_"] button:focus-visible *,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_cert_"] button:focus-visible *,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_exp_"] [data-testid="stButton"] > button:focus-visible *,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_edu_"] [data-testid="stButton"] > button:focus-visible *,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_skill_"] [data-testid="stButton"] > button:focus-visible *,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_proj_"] [data-testid="stButton"] > button:focus-visible *,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_lang_"] [data-testid="stButton"] > button:focus-visible *,
.st-key-cvb-middle-scroll-native [class*="st-key-vis_cert_"] [data-testid="stButton"] > button:focus-visible * {
  color: #fde047 !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-rem_bullet_"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-bullet-"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_bullet_"] [data-testid="stButton"] > button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-bullet-"] [data-testid="stButton"] > button {
  all: unset !important;
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  width: 28px !important;
  min-width: 28px !important;
  max-width: 28px !important;
  height: 28px !important;
  min-height: 28px !important;
  max-height: 28px !important;
  padding: 0 !important;
  border-radius: 7px !important;
  border: 0 !important;
  background: transparent !important;
  box-shadow: none !important;
  color: #7c8ba1 !important;
  cursor: pointer !important;
  transition: background-color .12s ease, color .12s ease !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-rem_bullet_"] [data-testid="stButton"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem-bullet-"] [data-testid="stButton"] {
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  width: 28px !important;
  min-width: 28px !important;
  max-width: 28px !important;
  align-self: center !important;
  margin-top: 1px !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-rem_bullet_"] button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-bullet-"] button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_bullet_"] [data-testid="stButton"] > button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-rem-bullet-"] [data-testid="stButton"] > button:hover {
  background: rgba(239, 68, 68, 0.18) !important;
  box-shadow: inset 0 0 0 1px rgba(239, 68, 68, 0.26) !important;
  color: #ef4444 !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-rem_bullet_"] button [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem-bullet-"] button [data-testid="stIconMaterial"] {
  font-size: 16px !important;
  line-height: 1 !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-rem_bullet_"] button:hover [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem-bullet-"] button:hover [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem_bullet_"] [data-testid="stButton"] > button:hover [data-testid="stIconMaterial"],
.st-key-cvb-middle-scroll-native [class*="st-key-rem-bullet-"] [data-testid="stButton"] > button:hover [data-testid="stIconMaterial"] {
  color: #ef4444 !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-exp-actions-"] [data-testid="stHorizontalBlock"] {
  justify-content: flex-end !important;
  align-items: center !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-exp-item-"] [data-testid="stHorizontalBlock"] > [data-testid="column"]:has([class*="st-key-rem_bullet_"]),
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-exp-item-"] [data-testid="stHorizontalBlock"] > [data-testid="column"]:has([class*="st-key-rem-bullet-"]) {
  display: flex !important;
  align-items: center !important;
  justify-content: center !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-add_b_"] [data-testid="stButton"] > button {
  display: inline-flex !important;
  align-items: center !important;
  gap: 4px !important;
  border: none !important;
  background: transparent !important;
  color: #0059b3 !important;
  font-size: 12px !important;
  font-weight: 500 !important;
  min-height: 16px !important;
  height: 16px !important;
  padding: 0 !important;
  justify-content: flex-start !important;
  box-shadow: none !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-add_b_"] [data-testid="stButton"] > button::before {
  content: "+" !important;
  margin-right: 2px !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-add_b_"] [data-testid="stButton"] > button:hover {
  color: rgba(0,89,179,0.80) !important;
  background: transparent !important;
}

.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-add_b_"] [data-testid="stButton"] > button,
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-add_b_"] button {
  display: inline-flex !important;
  align-items: center !important;
  gap: 4px !important;
  background: transparent !important;
  border: 0 !important;
  box-shadow: none !important;
  color: #0059b3 !important;
  height: 16px !important;
  min-height: 16px !important;
  padding: 0 !important;
  font-size: 12px !important;
  font-weight: 500 !important;
  line-height: 1 !important;
  justify-content: flex-start !important;
}
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-add_b_"] [data-testid="stButton"] > button *,
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-add_b_"] button * {
  color: #0059b3 !important;
  font-size: 12px !important;
  font-weight: 500 !important;
}
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-add_b_"] [data-testid="stButton"] > button:hover,
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-add_b_"] button:hover {
  background: transparent !important;
  color: rgba(0,89,179,0.80) !important;
}

/* Final CV Builder delete-button override:
   keep icon buttons transparent in all wrapper variants; only show red on hover/focus. */
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"] button,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem-exp-"] button,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"] button,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem-edu-"] button,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"] button,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem-skill-"] button,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_proj_"] button,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_lang_"] button,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_cert_"] button,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"] [data-testid="stButton"] > button,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"] [data-testid="stButton"] > button,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"] [data-testid="stButton"] > button,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_proj_"] [data-testid="stButton"] > button,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_lang_"] [data-testid="stButton"] > button,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_cert_"] [data-testid="stButton"] > button,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"] [data-baseweb="button"],
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"] [data-baseweb="button"],
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"] [data-baseweb="button"],
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_proj_"] [data-baseweb="button"],
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_lang_"] [data-baseweb="button"],
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_cert_"] [data-baseweb="button"] {
  background: transparent !important;
  background-color: transparent !important;
  background-image: none !important;
  border: 0 !important;
  box-shadow: none !important;
  filter: none !important;
  color: #64748b !important;
}
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"] button > div,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"] button > div,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"] button > div,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_proj_"] button > div,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_lang_"] button > div,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_cert_"] button > div,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"] [data-baseweb="button"] > div,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"] [data-baseweb="button"] > div,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"] [data-baseweb="button"] > div,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_proj_"] [data-baseweb="button"] > div,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_lang_"] [data-baseweb="button"] > div,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_cert_"] [data-baseweb="button"] > div,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"] button *,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"] button *,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"] button *,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_proj_"] button *,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_lang_"] button *,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_cert_"] button * {
  background: transparent !important;
  background-color: transparent !important;
  background-image: none !important;
  box-shadow: none !important;
  color: inherit !important;
}
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"] button:hover,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"] button:hover,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"] button:hover,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_proj_"] button:hover,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_lang_"] button:hover,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_cert_"] button:hover,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"] button:focus-visible,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"] button:focus-visible,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"] button:focus-visible,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_proj_"] button:focus-visible,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_lang_"] button:focus-visible,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_cert_"] button:focus-visible,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"] [data-baseweb="button"]:hover,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"] [data-baseweb="button"]:hover,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"] [data-baseweb="button"]:hover,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_proj_"] [data-baseweb="button"]:hover,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_lang_"] [data-baseweb="button"]:hover,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_cert_"] [data-baseweb="button"]:hover,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"] [data-baseweb="button"]:focus-visible,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"] [data-baseweb="button"]:focus-visible,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"] [data-baseweb="button"]:focus-visible,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_proj_"] [data-baseweb="button"]:focus-visible,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_lang_"] [data-baseweb="button"]:focus-visible,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-rem_cert_"] [data-baseweb="button"]:focus-visible {
  background: rgba(239, 68, 68, 0.14) !important;
  border-color: rgba(239, 68, 68, 0.78) !important;
  color: #dc2626 !important;
}
</style>
        """,
        unsafe_allow_html=True,
    )
    if is_dark:
        st.markdown(
            """
<style>
.st-key-cvb-middle-scroll-native .st-key-cvb-section-personal,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-summary,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-experience,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-education,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-skills,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-projects,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-languages,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-certifications,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-interests {
  background: #0f172a !important;
  border-color: #334155 !important;
  box-shadow: 0 1px 2px rgba(2, 6, 23, 0.45) !important;
}
.st-key-cvb-middle-scroll-native .st-key-cvb-section-header-personal,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-header-summary,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-header-experience,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-header-education,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-header-skills,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-header-projects,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-header-languages,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-header-certifications,
.st-key-cvb-middle-scroll-native .st-key-cvb-section-header-interests {
  background: #111827 !important;
  border-bottom-color: #334155 !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-header-"] .stMarkdown p {
  color: #e2e8f0 !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-header-"] .stMarkdown [data-testid="stIconMaterial"] {
  color: #60a5fa !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-content-"] {
  background: #0f172a !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-personal-inner-card"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-summary-inner-card"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-exp-item-"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-edu-item-"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-proj-item-"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-lang-item-"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-cert-item-"],
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-int-item-"] {
  background: #111827 !important;
  border-color: #334155 !important;
}
.st-key-cvb-middle-scroll-native .cvb-summary-counter,
.st-key-cvb-middle-scroll-native .cvb-date-field-label {
  color: #94a3b8 !important;
}
.st-key-cvb-middle-scroll-native div[data-baseweb="input"],
.st-key-cvb-middle-scroll-native div[data-baseweb="textarea"],
.st-key-cvb-middle-scroll-native div[data-baseweb="select"] > div,
.st-key-cvb-middle-scroll-native [data-testid="stPopover"] > button {
  background: #111827 !important;
  border-color: #475569 !important;
  color: #e2e8f0 !important;
}
.st-key-cvb-middle-scroll-native div[data-baseweb="input"] input,
.st-key-cvb-middle-scroll-native div[data-baseweb="textarea"] textarea,
.st-key-cvb-middle-scroll-native div[data-baseweb="select"] span {
  color: #e2e8f0 !important;
}
.st-key-cvb-middle-scroll-native div[data-baseweb="input"] > div,
.st-key-cvb-middle-scroll-native div[data-baseweb="textarea"] > div {
  background: transparent !important;
}
.st-key-cvb-middle-scroll-native div[data-baseweb="input"] input::placeholder,
.st-key-cvb-middle-scroll-native div[data-baseweb="textarea"] textarea::placeholder {
  color: #94a3b8 !important;
}
.st-key-cvb-middle-scroll-native div[data-baseweb="input"]:hover,
.st-key-cvb-middle-scroll-native div[data-baseweb="textarea"]:hover,
.st-key-cvb-middle-scroll-native div[data-baseweb="select"] > div:hover {
  background: #111827 !important;
  border-color: #475569 !important;
  box-shadow: none !important;
}
.st-key-cvb-middle-scroll-native div[data-baseweb="input"]:focus-within,
.st-key-cvb-middle-scroll-native div[data-baseweb="textarea"]:focus-within,
.st-key-cvb-middle-scroll-native [data-testid="stPopover"] > button:hover {
  background: #0b1220 !important;
  border-color: #60a5fa !important;
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.22) !important;
}
.st-key-cvb-middle-scroll-native .stTextInput label,
.st-key-cvb-middle-scroll-native .stTextArea label,
.st-key-cvb-middle-scroll-native .stSelectbox label,
.st-key-cvb-middle-scroll-native .stDateInput label {
  color: #cbd5e1 !important;
}
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] {
  background: #0f172a !important;
  border: 1px solid #334155 !important;
  box-shadow: 0 14px 30px rgba(2, 6, 23, 0.55) !important;
}
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] .stCaption,
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] .stCaption span {
  color: #cbd5e1 !important;
}
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] [data-testid="stButton"] > button {
  background: #111827 !important;
  border: 1px solid #475569 !important;
  color: #e2e8f0 !important;
}
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] [data-testid="stButton"] > button:hover {
  background: #1e293b !important;
  border-color: #60a5fa !important;
}
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] [class*="st-key-cvb-date-year-scroll-"]::-webkit-scrollbar-thumb,
[data-baseweb="popover"] [class*="st-key-cvb-date-popover-"] [class*="st-key-cvb-date-year-scroll-"] [data-testid="stVerticalBlock"]::-webkit-scrollbar-thumb {
  background: #475569 !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_add_"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_add_"] [data-testid="stButton"] > button {
  background: rgba(37, 99, 235, 0.18) !important;
  box-shadow: inset 0 0 0 1px rgba(96, 165, 250, 0.45) !important;
  color: #93c5fd !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-chevron-"] [data-testid="stButton"] > button,
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_toggle_"] [data-testid="stButton"] > button {
  background: transparent !important;
  border: 0 !important;
  color: #94a3b8 !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-section-chevron-"] [data-testid="stButton"] > button:hover,
.st-key-cvb-middle-scroll-native [class*="st-key-cvb_section_toggle_"] [data-testid="stButton"] > button:hover {
  background: rgba(37, 99, 235, 0.16) !important;
  border: 0 !important;
  color: #bfdbfe !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-add_b_"] [data-testid="stButton"] > button,
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [class*="st-key-add_b_"] [data-testid="stButton"] > button {
  color: #93c5fd !important;
}
.st-key-cvb-middle-scroll-native [class*="st-key-rem_exp_"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_edu_"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_skill_"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_proj_"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_lang_"] button,
.st-key-cvb-middle-scroll-native [class*="st-key-rem_cert_"] button {
  color: #94a3b8 !important;
}

</style>
            """,
            unsafe_allow_html=True,
        )


def _inject_builder_final_alignment_overrides() -> None:
    """Last-pass CSS overrides to defeat global theme alignment defaults."""
    st.markdown(
        """
<style>
[data-testid="stAppViewContainer"]:has(.st-key-cvb-page-native),
[data-testid="stAppViewContainer"]:has(.st-key-cvb-page-native) > section.main,
[data-testid="stMain"]:has(.st-key-cvb-page-native) {
  width: 100vw !important;
  max-width: 100vw !important;
  overflow: hidden !important;
  scrollbar-gutter: unset !important;
  padding-right: 0 !important;
  margin-right: 0 !important;
}
html:has(.st-key-cvb-page-native),
body:has(.st-key-cvb-page-native) {
  overflow-y: hidden !important;
  scrollbar-gutter: unset !important;
}
[data-testid="stMainBlockContainer"]:has(.st-key-cvb-page-native),
[data-testid="stMainBlockContainer"]:has(.st-key-cvb-page-native) .block-container {
  width: 100vw !important;
  max-width: 100vw !important;
  padding-right: 0 !important;
  margin-right: 0 !important;
  scrollbar-gutter: unset !important;
  overflow: hidden !important;
}
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-toolbar-native,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-toolbar-native > div,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-toolbar-native [data-testid="stVerticalBlock"],
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-toolbar-native [data-testid="stElementContainer"] {
  margin: 0 !important;
  padding-top: 0 !important;
  padding-bottom: 0 !important;
}
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-toolbar-native [data-testid="stHorizontalBlock"] {
  align-items: center !important;
  min-height: 56px !important;
  height: 56px !important;
}
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-toolbar-native [data-testid="stHorizontalBlock"] > [data-testid="column"] {
  align-self: stretch !important;
  display: flex !important;
  align-items: center !important;
}
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-toolbar-native [data-testid="stHorizontalBlock"] > [data-testid="column"] > div,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-toolbar-native [data-testid="stHorizontalBlock"] > [data-testid="column"] [data-testid="stVerticalBlock"] {
  display: flex !important;
  align-items: center !important;
  width: 100% !important;
  margin: 0 !important;
  padding: 0 !important;
}
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-toolbar-native [data-testid="stButton"],
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-toolbar-native [data-testid="stDownloadButton"],
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-toolbar-native [data-testid="stTextInput"] {
  margin: 0 !important;
  padding: 0 !important;
}
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-main-native,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-main-native > div,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-main-native > [data-testid="stVerticalBlock"],
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-main-native > [data-testid="stVerticalBlock"] > [data-testid="stElementContainer"] {
  margin-top: 0 !important;
  padding-top: 0 !important;
}
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .st-key-cvb-left-scroll-native .cvb-rail-heading,
[data-testid="stAppViewContainer"] .st-key-cvb-page-native .cvb-rail-heading {
  margin-top: 0 !important;
}
</style>
""",
        unsafe_allow_html=True,
    )


def _inject_builder_css_native(is_dark: bool) -> None:
    page_bg = "#0b1220" if is_dark else "#f3f5f8"
    border = "#334155" if is_dark else "#d3dce8"
    toolbar_input_bg = "#1e293b" if is_dark else "#ffffff"
    toolbar_input_brd = "#475569" if is_dark else "#d7e1ec"
    toolbar_input_text = "#e2e8f0" if is_dark else "#0f172a"
    saved_bg = "rgba(37,99,235,0.15)" if is_dark else "rgba(0, 89, 179, 0.10)"
    saved_color = "#93c5fd" if is_dark else "#0059B3"
    saved_brd = "rgba(37,99,235,0.30)" if is_dark else "rgba(0, 89, 179, 0.22)"
    toolbar_btn_color = "#94a3b8" if is_dark else "#65758B"
    rail_heading_color = "#94a3b8" if is_dark else "#65758b"
    rail_body_text = "#cbd5e1" if is_dark else "#334155"
    rail_divider = "#334155" if is_dark else "#dbe3ef"
    scroll_thumb = "#475569" if is_dark else "#8d97a5"
    scroll_thumb_hover = "#64748b" if is_dark else "#748193"
    left_slider_border = "#0f172a" if is_dark else "#ffffff"
    preview_tools_bg = "#0f172a" if is_dark else "#f6f7f9"
    toolbar_hover_bg = "rgba(148,163,184,0.14)" if is_dark else "#eff4fa"
    toolbar_hover_color = "#bfdbfe" if is_dark else "#0d5ec0"
    toolbar_save_hover_bg = "rgba(16,185,129,0.18)" if is_dark else "#ebf8f1"
    toolbar_save_hover_color = "#6ee7b7" if is_dark else "#0f8a4c"
    # Segmented control surrounding Import / Backup / Save
    segment_bg = "#1e293b" if is_dark else "#ffffff"
    segment_brd = "#475569" if is_dark else "#d7e1ec"
    segment_divider = "#334155" if is_dark else "#e4ebf3"
    segment_shadow = "0 1px 2px rgba(0,0,0,0.35)" if is_dark else "0 1px 2px rgba(15,23,42,0.04)"
    # Reset (destructive) button
    reset_color = "#cbd5e1" if is_dark else "#64748b"
    reset_hover_bg = "rgba(239,68,68,0.14)" if is_dark else "#fef2f2"
    reset_hover_color = "#fca5a5" if is_dark else "#dc2626"
    reset_hover_brd = "rgba(239,68,68,0.45)" if is_dark else "#fecaca"
    middle_panel_bg = "#0f172a" if is_dark else "#f3f5f8"
    right_panel_bg = "#0b1220" if is_dark else "#f6f7f9"
    left_panel_bg = "#0f172a" if is_dark else "#f7f9fc"
    scroll_track = "#111827" if is_dark else "#e6ebf2"
    expander_card_bg = "#0f172a" if is_dark else "#ffffff"
    expander_content_bg = "#0f172a" if is_dark else "#ffffff"
    expander_border = "#334155" if is_dark else "#d3dce8"
    card_shadow = (
        "0 1px 2px rgba(2, 6, 23, 0.45)" if is_dark else "0 1px 2px rgba(15, 23, 42, 0.05)"
    )
    field_bg = "#111827" if is_dark else "rgba(243,245,247,0.75)"
    field_border = "#475569" if is_dark else "#d1dae6"
    field_text = "#e2e8f0" if is_dark else "#0f172a"
    field_focus_bg = "#0b1220" if is_dark else "#ffffff"
    field_focus_border = "#60a5fa" if is_dark else "#0b63ce"
    field_focus_ring = (
        "0 0 0 3px rgba(59,130,246,0.22)" if is_dark else "0 0 0 3px rgba(11,99,206,0.14)"
    )
    label_color = "#cbd5e1" if is_dark else "#64748b"
    accent_ring_inner = "#0f172a" if is_dark else "#ffffff"
    cur_accent = st.session_state.get("cvb_accent_color", ACCENT_COLORS[0])
    native_dot_parts: list[str] = []
    for i, color in enumerate(ACCENT_COLORS):
        ring = (
            f"box-shadow:0 0 0 2px {accent_ring_inner},0 0 0 4px {color} !important;"
            if color == cur_accent
            else ""
        )
        native_dot_parts.append(
            f'.st-key-cvb-color-dots-native [class*="st-key-acc_native_{i}"] button '
            f"{{ background:{color} !important; {ring} }}"
        )
    native_dot_css = "\n".join(native_dot_parts)
    st.markdown(
        f"""<style>
.site-footer-band {{ display:none !important; }}
body:has(.st-key-cvb-page-native) {{
  height: 100vh !important;
  height: 100dvh !important;
  overflow: hidden !important;
  overflow-y: hidden !important;
  margin: 0 !important;
  padding: 0 !important;
}}
[data-testid="stAppViewContainer"]:has(.st-key-cvb-page-native),
[data-testid="stAppViewContainer"]:has(.st-key-cvb-page-native) > .main,
[data-testid="stApp"]:has(.st-key-cvb-page-native),
section[data-testid="stMain"]:has(.st-key-cvb-page-native) {{
  height: 100vh !important;
  height: 100dvh !important;
  max-height: 100vh !important;
  max-height: 100dvh !important;
  width: 100vw !important;
  max-width: 100vw !important;
  scrollbar-gutter: unset !important;
  overflow: hidden !important;
  padding-right: 0 !important;
  margin-right: 0 !important;
}}
.st-key-cvb-page-native {{
  height: calc(100vh - var(--excelcv-fixed-header-space, 78px)) !important;
  height: calc(100dvh - var(--excelcv-fixed-header-space, 78px)) !important;
  max-height: calc(100vh - var(--excelcv-fixed-header-space, 78px)) !important;
  max-height: calc(100dvh - var(--excelcv-fixed-header-space, 78px)) !important;
  min-height: 0 !important;
  display: flex !important;
  flex-direction: column !important;
  gap: 0 !important;
  row-gap: 0 !important;
  column-gap: 0 !important;
  overflow: hidden !important;
  background: {page_bg} !important;
  margin: 0 !important;
  padding: 0 !important;
  --cvb-workspace-h: calc(100vh - var(--excelcv-fixed-header-space, 78px) - 56px);
  --cvb-workspace-h: calc(100dvh - var(--excelcv-fixed-header-space, 78px) - 56px);
}}
.st-key-cvb-page-native > [data-testid="stLayoutWrapper"] {{
  margin: 0 !important;
  padding: 0 !important;
}}
.st-key-cvb-page-native > [data-testid="stLayoutWrapper"] > [data-testid="stVerticalBlock"] {{
  margin: 0 !important;
  padding: 0 !important;
  gap: 0 !important;
  row-gap: 0 !important;
}}
.st-key-cvb-page-native > [data-testid="stVerticalBlock"] {{
  margin: 0 !important;
  padding: 0 !important;
  gap: 0 !important;
  row-gap: 0 !important;
  display: flex !important;
  flex-direction: column !important;
  min-height: 0 !important;
  height: 100% !important;
}}
.st-key-cvb-page-native > [data-testid="stVerticalBlock"] > [data-testid="stElementContainer"],
.st-key-cvb-page-native > [data-testid="stVerticalBlock"] > div,
.st-key-cvb-page-native > [data-testid="stVerticalBlock"] > div > [data-testid="stElementContainer"] {{
  margin: 0 !important;
  padding: 0 !important;
  min-height: 0 !important;
}}
.st-key-cvb-page-native > [data-testid="stVerticalBlock"] > [data-testid="stElementContainer"]:empty,
.st-key-cvb-page-native > [data-testid="stVerticalBlock"] > div:empty,
.st-key-cvb-page-native > [data-testid="stVerticalBlock"] > div > [data-testid="stElementContainer"]:empty {{
  display: none !important;
}}
.st-key-cvb-page-native [data-testid="stElementContainer"]:has(.st-key-cvb-toolbar-native) {{
  margin: 0 !important;
  padding: 0 !important;
}}
.st-key-cvb-page-native [data-testid="stElementContainer"]:has(.st-key-cvb-main-native) {{
  margin: 0 !important;
  padding: 0 !important;
  flex: 1 1 auto !important;
  min-height: 0 !important;
  display: flex !important;
  flex-direction: column !important;
}}
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] {{
  gap: 0 !important;
  row-gap: 0 !important;
}}
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] > div:has(.st-key-cvb-page-native),
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] > div:has(.st-key-cvb-toolbar-native),
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] > [data-testid="stElementContainer"]:has(.st-key-cvb-page-native) {{
  margin-top: 0 !important;
  padding-top: 0 !important;
}}
.st-key-cvb-page-native > div,
.st-key-cvb-page-native [data-testid="stVerticalBlock"] {{
  margin-top: 0 !important;
  padding-top: 0 !important;
  gap: 0 !important;
}}
[data-testid="stAppViewContainer"]:has(.st-key-cvb-page-native),
[data-testid="stMain"]:has(.st-key-cvb-page-native) {{
  height: 100vh !important;
  height: 100dvh !important;
  overflow: hidden !important;
}}
[data-testid="stMainBlockContainer"]:has(.st-key-cvb-page-native),
[data-testid="stMainBlockContainer"]:has(.st-key-cvb-page-native) .block-container,
section[data-testid="stMain"]:has(.st-key-cvb-page-native) .block-container {{
  height: 100vh !important;
  height: 100dvh !important;
  max-height: 100vh !important;
  max-height: 100dvh !important;
  width: 100vw !important;
  max-width: 100vw !important;
  padding-right: 0 !important;
  margin-right: 0 !important;
  scrollbar-gutter: unset !important;
  min-height: 0 !important;
  overflow: hidden !important;
  padding: 0 !important;
  margin: 0 !important;
  padding-bottom: 0 !important;
}}
.st-key-cvb-toolbar-native {{
  height: 56px !important;
  min-height: 56px !important;
  display: flex !important;
  align-items: center !important;
  flex-shrink: 0 !important;
  background: transparent !important;
  border-top: 0 !important;
  border-bottom: 0 !important;
  border-radius: 0;
  padding: 0 20px !important;
  margin: 0 !important;
}}
.st-key-cvb-page-native [data-testid="stElementContainer"]:has(.st-key-cvb-reset-float-native) {{
  margin: 0 !important;
  padding: 0 !important;
  height: 0 !important;
  min-height: 0 !important;
  overflow: visible !important;
}}
.st-key-cvb-reset-float-native {{
  display: none !important;
  pointer-events: none !important;
  position: fixed !important;
  top: calc(var(--excelcv-fixed-header-space, 78px) + 12px) !important;
  right: 16px !important;
  width: min(520px, calc(100vw - 24px)) !important;
  z-index: 1250 !important;
  border: 1px solid #f5c2c7 !important;
  border-radius: 12px !important;
  background: #fff7f7 !important;
  box-shadow: 0 14px 30px rgba(15, 23, 42, 0.16) !important;
  padding: 18px 20px 16px !important;
}}
body.cvb-reset-open .st-key-cvb-reset-float-native {{
  display: block !important;
  pointer-events: auto !important;
}}
.st-key-cvb-reset-float-native > [data-testid="stVerticalBlock"] {{
  display: flex !important;
  flex-direction: column !important;
  align-items: stretch !important;
  gap: 14px !important;
}}
.st-key-cvb-reset-float-actions {{
  margin: 0 !important;
  display: block !important;
  clear: both !important;
}}
.st-key-cvb-reset-float-actions [data-testid="stHorizontalBlock"] {{
  gap: 8px !important;
  align-items: center !important;
  justify-content: center !important;
}}
.st-key-cvb-reset-float-actions [data-testid="stHorizontalBlock"] > [data-testid="column"] {{
  display: flex !important;
  justify-content: center !important;
  align-items: center !important;
}}
.st-key-cvb-reset-float-actions [data-testid="stButton"] {{
  margin: 0 !important;
  padding: 0 !important;
}}
.st-key-cvb-reset-float-native .cvb-reset-float-title {{
  margin: 0 0 8px 0 !important;
  color: #9f1239 !important;
  font-size: 14px !important;
  font-weight: 700 !important;
}}
.st-key-cvb-reset-float-native .cvb-reset-float-msg {{
  margin: 0 !important;
  padding: 0 8px !important;
  color: #6b2138 !important;
  font-size: 13px !important;
  line-height: 1.5 !important;
  text-align: center !important;
  display: block !important;
  margin-bottom: 2px !important;
}}
/* Match My CVs confirm-button behavior (transparent base, red/green hover), small size. */
[data-testid="stAppViewContainer"] .st-key-cvb-reset-float-native [class*="st-key-btn_confirm_reset_native"][class*="st-key-btn_confirm_reset_native"] button,
[data-testid="stAppViewContainer"] .st-key-cvb-reset-float-native [class*="st-key-btn_confirm_reset_native"][class*="st-key-btn_confirm_reset_native"] button:focus,
[data-testid="stAppViewContainer"] .st-key-cvb-reset-float-native [class*="st-key-btn_confirm_reset_native"][class*="st-key-btn_confirm_reset_native"] [data-baseweb="button"] {{
  background: transparent !important;
  background-color: transparent !important;
  background-image: none !important;
  box-shadow: none !important;
  border-radius: 8px !important;
  width: auto !important;
  min-width: 96px !important;
  min-height: 36px !important;
  height: 36px !important;
  padding: 0 12px !important;
  font-weight: 600 !important;
}}
[data-testid="stAppViewContainer"] .st-key-cvb-reset-float-native [class*="st-key-btn_confirm_reset_native"][class*="st-key-btn_confirm_reset_native"] button *,
[data-testid="stAppViewContainer"] .st-key-cvb-reset-float-native [class*="st-key-btn_confirm_reset_native"][class*="st-key-btn_confirm_reset_native"] button p {{
  background: transparent !important;
  background-color: transparent !important;
  background-image: none !important;
  box-shadow: none !important;
}}
[data-testid="stAppViewContainer"] .st-key-cvb-reset-float-native [class*="st-key-btn_confirm_reset_native"][class*="st-key-btn_confirm_reset_native"] button {{
  color: #ef4444 !important;
  border: 1px solid rgba(239, 68, 68, 0.45) !important;
}}
[data-testid="stAppViewContainer"] .st-key-cvb-reset-float-native [class*="st-key-btn_confirm_reset_native"][class*="st-key-btn_confirm_reset_native"] button * {{
  color: #ef4444 !important;
}}
[data-testid="stAppViewContainer"] .st-key-cvb-reset-float-native [class*="st-key-btn_confirm_reset_native"][class*="st-key-btn_confirm_reset_native"] button:hover {{
  background: rgba(239, 68, 68, 0.12) !important;
  background-color: rgba(239, 68, 68, 0.12) !important;
  border-color: rgba(239, 68, 68, 0.65) !important;
}}
.st-key-cvb-toolbar-actions-native .cvb-reset-open-native {{
  appearance: none !important;
  border: 1px solid transparent !important;
  background: transparent !important;
  color: {reset_color} !important;
  border-radius: 8px !important;
  min-height: 36px !important;
  height: 36px !important;
  padding: 0 12px !important;
  font-size: 13.5px !important;
  font-weight: 500 !important;
  cursor: pointer !important;
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  gap: 6px !important;
  transition: background-color .16s ease, color .16s ease, border-color .16s ease !important;
}}
.st-key-cvb-toolbar-actions-native .cvb-reset-open-native::before {{
  content: "";
  display: inline-block;
  width: 14px;
  height: 14px;
  background-color: currentColor;
  -webkit-mask-repeat: no-repeat;
  -webkit-mask-position: center;
  -webkit-mask-size: 14px 14px;
  mask-repeat: no-repeat;
  mask-position: center;
  mask-size: 14px 14px;
  -webkit-mask-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' fill='none' viewBox='0 0 24 24' stroke='%23000' stroke-width='2'%3E%3Cpath stroke-linecap='round' stroke-linejoin='round' d='M3 12a9 9 0 1 0 3-6.7L3 8'/%3E%3Cpath stroke-linecap='round' stroke-linejoin='round' d='M3 3v5h5'/%3E%3C/svg%3E");
  mask-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' fill='none' viewBox='0 0 24 24' stroke='%23000' stroke-width='2'%3E%3Cpath stroke-linecap='round' stroke-linejoin='round' d='M3 12a9 9 0 1 0 3-6.7L3 8'/%3E%3Cpath stroke-linecap='round' stroke-linejoin='round' d='M3 3v5h5'/%3E%3C/svg%3E");
}}
.st-key-cvb-toolbar-actions-native .cvb-reset-open-native:hover,
.st-key-cvb-toolbar-actions-native .cvb-reset-open-native:focus-visible {{
  background: {reset_hover_bg} !important;
  border-color: {reset_hover_brd} !important;
  color: {reset_hover_color} !important;
}}
.st-key-cvb-reset-float-native .cvb-reset-cancel-native {{
  appearance: none !important;
  border: 1px solid #d1d5db !important;
  background: transparent !important;
  color: #334155 !important;
  border-radius: 8px !important;
  min-height: 36px !important;
  height: 36px !important;
  padding: 0 12px !important;
  font-size: 14px !important;
  font-weight: 600 !important;
  cursor: pointer !important;
}}
.st-key-cvb-reset-float-native .cvb-reset-cancel-native:hover,
.st-key-cvb-reset-float-native .cvb-reset-cancel-native:focus-visible {{
  background: rgba(34, 197, 94, 0.12) !important;
  border-color: rgba(34, 197, 94, 0.55) !important;
  color: #15803d !important;
}}
@media (max-width: 760px) {{
  .st-key-cvb-reset-float-native {{
    left: 12px !important;
    right: 12px !important;
    width: auto !important;
  }}
}}

.st-key-cvb-toolbar-native > [data-testid="stLayoutWrapper"],
.st-key-cvb-toolbar-native > [data-testid="stElementContainer"] {{
  margin: 0 !important;
  padding: 0 !important;
}}
.st-key-cvb-toolbar-native > div,
.st-key-cvb-toolbar-native [data-testid="stVerticalBlock"] {{
  margin-top: 0 !important;
  padding-top: 0 !important;
  margin-bottom: 0 !important;
  padding-bottom: 0 !important;
}}
.st-key-cvb-toolbar-native [data-testid="stHorizontalBlock"] {{
  height: 100% !important;
  align-items: center !important;
}}
.st-key-cvb-toolbar-native [data-testid="stHorizontalBlock"] > [data-testid="column"] {{
  height: 100% !important;
  display: flex !important;
  align-items: center !important;
}}
.st-key-cvb-toolbar-native [data-testid="stHorizontalBlock"] > [data-testid="column"] > div,
.st-key-cvb-toolbar-native [data-testid="stHorizontalBlock"] > [data-testid="column"] [data-testid="stElementContainer"],
.st-key-cvb-toolbar-native [data-testid="stHorizontalBlock"] > [data-testid="column"] [data-testid="stVerticalBlock"] {{
  margin: 0 !important;
  padding: 0 !important;
  display: flex !important;
  align-items: center !important;
}}
.st-key-cvb-toolbar-native [data-testid="stMarkdownContainer"] p,
.st-key-cvb-toolbar-native p {{
  margin: 0 !important;
}}
.cvb-saved-ts-native {{
  display:inline-flex;
  align-items:center;
  gap: 6px;
  min-height: 26px;
  padding: 3px 12px;
  border-radius:999px;
  background: {saved_bg};
  color:{saved_color};
  font-size:12px;
  font-weight:500;
  line-height: 1;
  border:1px solid {saved_brd};
  white-space:nowrap;
  margin-left: auto !important;
}}
.cvb-saved-ts-native::before {{
  content: "";
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: {saved_color};
  box-shadow: 0 0 0 2px {saved_bg};
  flex-shrink: 0;
}}
/* Title input width is now controlled in the inline meta group below */
.st-key-cvb_toolbar_title_native {{
  min-width: 260px !important;
  max-width: 280px !important;
  width: 280px !important;
  flex: 0 0 auto !important;
}}
.st-key-cvb_toolbar_title_native label {{
  display: none !important;
}}
.st-key-cvb_toolbar_title_native [data-baseweb="input"] {{
  border-radius: 8px !important;
  border: 1px solid {toolbar_input_brd} !important;
  background: {toolbar_input_bg} !important;
  min-height: 38px !important;
}}
.st-key-cvb_toolbar_title_native input {{
  font-size: 13px !important;
  font-weight: 500 !important;
  color: {toolbar_input_text} !important;
}}
.st-key-cvb-toolbar-actions-native [data-testid="stHorizontalBlock"] {{
  align-items: center !important;
  justify-content: flex-end !important;
  gap: 0 !important;
  flex-wrap: nowrap !important;
  white-space: nowrap !important;
}}
/* Spacing between the segment (cols 1-3), Download PDF (col 4), and Reset (col 5) */
.st-key-cvb-toolbar-actions-native [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(4) {{
  margin-left: 14px !important;
}}
.st-key-cvb-toolbar-actions-native [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(5) {{
  margin-left: 8px !important;
}}
.st-key-cvb-toolbar-actions-native {{
  display: block !important;
  width: 100% !important;
  margin-left: 0 !important;
}}
.st-key-cvb-toolbar-actions-native > div,
.st-key-cvb-toolbar-actions-native [data-testid="stVerticalBlock"],
.st-key-cvb-toolbar-actions-native [data-testid="stHorizontalBlock"] {{
  width: 100% !important;
  margin-left: 0 !important;
}}
.st-key-cvb-toolbar-actions-native [data-testid="column"] {{
  flex: 0 0 auto !important;
  width: auto !important;
  min-width: fit-content !important;
}}
.st-key-cvb-toolbar-actions-native [data-testid="stButton"] > button,
.st-key-cvb-toolbar-actions-native [data-testid="stDownloadButton"] > button,
.st-key-cvb-toolbar-actions-native .cvb-reset-open-native {{
  height: 36px !important;
  min-height: 36px !important;
  max-height: 36px !important;
  padding: 0 12px !important;
  line-height: 1 !important;
  margin: 0 !important;
  border-radius: 8px !important;
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
}}
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_import button,
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_backup button,
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_save button {{
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  gap: 6px !important;
  white-space: nowrap !important;
  writing-mode: horizontal-tb !important;
  text-orientation: mixed !important;
  word-break: normal !important;
  overflow-wrap: normal !important;
  width: 100% !important;
  min-width: 0 !important;
  max-width: none !important;
  height: 36px !important;
  padding: 0 14px !important;
  outline: none !important;
  background: {segment_bg} !important;
  color: {toolbar_btn_color} !important;
  box-shadow: none !important;
  font-size: 13.5px !important;
  font-weight: 500 !important;
  flex-direction: row !important;
  cursor: pointer !important;
  transition: background-color .16s ease, color .16s ease, box-shadow .16s ease !important;
  position: relative !important;
}}
/* Segment: shared border, dividers between, rounded only on outer corners */
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_import button {{
  border: 1px solid {segment_brd} !important;
  border-right: 1px solid {segment_divider} !important;
  border-radius: 8px 0 0 8px !important;
  box-shadow: {segment_shadow} !important;
}}
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_backup button {{
  border-top: 1px solid {segment_brd} !important;
  border-bottom: 1px solid {segment_brd} !important;
  border-left: 0 !important;
  border-right: 1px solid {segment_divider} !important;
  border-radius: 0 !important;
  box-shadow: {segment_shadow} !important;
}}
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_save button {{
  border: 1px solid {segment_brd} !important;
  border-left: 0 !important;
  border-radius: 0 8px 8px 0 !important;
  box-shadow: {segment_shadow} !important;
}}
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_import button::before,
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_backup button::before,
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_save button::before {{
  content: "" !important;
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  width: 16px !important;
  height: 16px !important;
  margin-right: 4px !important;
  line-height: 1 !important;
  background-color: currentColor !important;
  -webkit-mask-repeat: no-repeat !important;
  -webkit-mask-position: center !important;
  -webkit-mask-size: 16px 16px !important;
  mask-repeat: no-repeat !important;
  mask-position: center !important;
  mask-size: 16px 16px !important;
}}
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_import button::before {{
  -webkit-mask-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' fill='none' viewBox='0 0 24 24' stroke='%23000' stroke-width='2'%3E%3Cpath stroke-linecap='round' stroke-linejoin='round' d='M12 16V4m0 0l-4 4m4-4l4 4M4 16v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2'/%3E%3C/svg%3E") !important;
  mask-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' fill='none' viewBox='0 0 24 24' stroke='%23000' stroke-width='2'%3E%3Cpath stroke-linecap='round' stroke-linejoin='round' d='M12 16V4m0 0l-4 4m4-4l4 4M4 16v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2'/%3E%3C/svg%3E") !important;
}}
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_backup button::before {{
  -webkit-mask-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' fill='none' viewBox='0 0 24 24' stroke='%23000' stroke-width='2'%3E%3Cpath stroke-linecap='round' stroke-linejoin='round' d='M4 7a2 2 0 0 1 2-2h9l5 5v9a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V7z'/%3E%3Cpath stroke-linecap='round' stroke-linejoin='round' d='M9 3v5h6'/%3E%3C/svg%3E") !important;
  mask-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' fill='none' viewBox='0 0 24 24' stroke='%23000' stroke-width='2'%3E%3Cpath stroke-linecap='round' stroke-linejoin='round' d='M4 7a2 2 0 0 1 2-2h9l5 5v9a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V7z'/%3E%3Cpath stroke-linecap='round' stroke-linejoin='round' d='M9 3v5h6'/%3E%3C/svg%3E") !important;
}}
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_save button::before {{
  -webkit-mask-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' fill='none' viewBox='0 0 24 24' stroke='%23000' stroke-width='2'%3E%3Cpath stroke-linecap='round' stroke-linejoin='round' d='M19 21H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h11l5 5v9a2 2 0 0 1-2 2z'/%3E%3Cpath stroke-linecap='round' stroke-linejoin='round' d='M17 21v-8H7v8'/%3E%3Cpath stroke-linecap='round' stroke-linejoin='round' d='M7 3v5h8'/%3E%3C/svg%3E") !important;
  mask-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' fill='none' viewBox='0 0 24 24' stroke='%23000' stroke-width='2'%3E%3Cpath stroke-linecap='round' stroke-linejoin='round' d='M19 21H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h11l5 5v9a2 2 0 0 1-2 2z'/%3E%3Cpath stroke-linecap='round' stroke-linejoin='round' d='M17 21v-8H7v8'/%3E%3Cpath stroke-linecap='round' stroke-linejoin='round' d='M7 3v5h8'/%3E%3C/svg%3E") !important;
}}
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_import button:hover,
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_import button:focus-visible,
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_backup button:hover,
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_backup button:focus-visible {{
  background: {toolbar_hover_bg} !important;
  color: {toolbar_hover_color} !important;
  z-index: 2 !important;
}}
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_save button:hover,
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_save button:focus-visible {{
  background: {toolbar_save_hover_bg} !important;
  color: {toolbar_save_hover_color} !important;
  z-index: 2 !important;
}}
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_download button[kind="primary"],
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_download button[data-testid="baseButton-primary"] {{
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  gap: 6px !important;
  white-space: nowrap !important;
  height: 36px !important;
  width: 138px !important;
  min-width: 138px !important;
  max-width: 138px !important;
  padding: 0 12px !important;
  border-radius: 8px !important;
  background:#0059B3 !important;
  border-color:#0059B3 !important;
  border: none !important;
  color:#FAFAFA !important;
  font-size: 14px !important;
  font-weight: 600 !important;
  line-height: 1 !important;
  text-shadow: none !important;
  transition: background-color .16s ease, color .16s ease !important;
}}
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_download button[kind="primary"]::before,
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_download button[data-testid="baseButton-primary"]::before {{
  content: "" !important;
  display: inline-flex !important;
  width: 14px !important;
  height: 14px !important;
  margin-right: 4px !important;
  line-height: 1 !important;
  background-color: #FAFAFA !important;
  -webkit-mask-repeat: no-repeat !important;
  -webkit-mask-position: center !important;
  -webkit-mask-size: 14px 14px !important;
  mask-repeat: no-repeat !important;
  mask-position: center !important;
  mask-size: 14px 14px !important;
  -webkit-mask-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4' fill='none' stroke='%23000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'/%3E%3Cpolyline points='7 10 12 15 17 10' fill='none' stroke='%23000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'/%3E%3Cline x1='12' y1='15' x2='12' y2='3' fill='none' stroke='%23000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E") !important;
  mask-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4' fill='none' stroke='%23000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'/%3E%3Cpolyline points='7 10 12 15 17 10' fill='none' stroke='%23000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'/%3E%3Cline x1='12' y1='15' x2='12' y2='3' fill='none' stroke='%23000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E") !important;
}}
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_download button[kind="primary"]:hover,
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_download button[kind="primary"]:focus-visible,
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_download button[data-testid="baseButton-primary"]:hover,
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_download button[data-testid="baseButton-primary"]:focus-visible {{
  background: #0059B3 !important;
  border-color: #0059B3 !important;
  box-shadow: 0 1px 2px rgba(0, 89, 179, 0.32), 0 0 0 3px rgba(0, 89, 179, 0.20) !important;
  color: #FAFAFA !important;
}}
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_download button,
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_download button *,
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_download button p,
.st-key-cvb-toolbar-actions-native .st-key-cvb_toolbar_download button span {{
  color: #FAFAFA !important;
}}
.st-key-cvb-toolbar-actions-native button p {{
  margin: 0 !important;
  line-height: 1 !important;
}}
.st-key-cvb-main-native {{
  height: var(--cvb-workspace-h) !important;
  max-height: var(--cvb-workspace-h) !important;
  flex: 1 1 auto !important;
  min-height: 0 !important;
  overflow: hidden !important;
  padding: 0 !important;
  margin: 0 !important;
  margin-top: 0 !important;
  padding-top: 0 !important;
}}
.st-key-cvb-main-native > div,
.st-key-cvb-main-native > [data-testid="stVerticalBlock"],
.st-key-cvb-main-native > [data-testid="stVerticalBlock"] > div,
.st-key-cvb-main-native > [data-testid="stVerticalBlock"] > [data-testid="stElementContainer"] {{
  margin: 0 !important;
  padding: 0 !important;
  gap: 0 !important;
  row-gap: 0 !important;
}}
.st-key-cvb-main-native [data-testid="stElementContainer"]:has(> [data-testid="stHorizontalBlock"]) {{
  margin: 0 !important;
  padding: 0 !important;
}}
.st-key-cvb-main-native > [data-testid="stHorizontalBlock"],
.st-key-cvb-main-native > div > [data-testid="stHorizontalBlock"],
.st-key-cvb-main-native [data-testid="stElementContainer"]:has(> [data-testid="stHorizontalBlock"]) > [data-testid="stHorizontalBlock"] {{
  height: var(--cvb-workspace-h) !important;
  max-height: var(--cvb-workspace-h) !important;
  min-height: 0 !important;
  align-items: stretch !important;
  gap: 0 !important;
  column-gap: 0 !important;
  row-gap: 0 !important;
}}
.st-key-cvb-main-native > [data-testid="stHorizontalBlock"] > [data-testid="column"],
.st-key-cvb-main-native > div > [data-testid="stHorizontalBlock"] > [data-testid="column"],
.st-key-cvb-main-native [data-testid="stElementContainer"]:has(> [data-testid="stHorizontalBlock"]) > [data-testid="stHorizontalBlock"] > [data-testid="column"] {{
  height: 100% !important;
  min-height: 0 !important;
  padding: 0 !important;
  margin: 0 !important;
}}
.st-key-cvb-main-native > [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(1),
.st-key-cvb-main-native > div > [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(1),
.st-key-cvb-main-native [data-testid="stElementContainer"]:has(> [data-testid="stHorizontalBlock"]) > [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(1) {{
  flex: 0 0 256px !important;
  width: 256px !important;
  min-width: 256px !important;
  max-width: 256px !important;
}}
.st-key-cvb-main-native > [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(2),
.st-key-cvb-main-native > div > [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(2),
.st-key-cvb-main-native [data-testid="stElementContainer"]:has(> [data-testid="stHorizontalBlock"]) > [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(2) {{
  flex: 9 1 0 !important;
  width: auto !important;
  max-width: none !important;
  min-width: 0 !important;
}}
.st-key-cvb-main-native > [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(3),
.st-key-cvb-main-native > div > [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(3),
.st-key-cvb-main-native [data-testid="stElementContainer"]:has(> [data-testid="stHorizontalBlock"]) > [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(3) {{
  flex: 7 1 0 !important;
  width: auto !important;
  max-width: none !important;
  min-width: 0 !important;
}}
.st-key-cvb-main-native > [data-testid="stHorizontalBlock"] > [data-testid="column"] > div,
.st-key-cvb-main-native > [data-testid="stHorizontalBlock"] > [data-testid="column"] [data-testid="stElementContainer"],
.st-key-cvb-main-native > [data-testid="stHorizontalBlock"] > [data-testid="column"] [data-testid="stVerticalBlockBorderWrapper"],
.st-key-cvb-main-native > [data-testid="stHorizontalBlock"] > [data-testid="column"] [data-testid="stVerticalBlock"],
.st-key-cvb-main-native > div > [data-testid="stHorizontalBlock"] > [data-testid="column"] > div,
.st-key-cvb-main-native > div > [data-testid="stHorizontalBlock"] > [data-testid="column"] [data-testid="stElementContainer"],
.st-key-cvb-main-native > div > [data-testid="stHorizontalBlock"] > [data-testid="column"] [data-testid="stVerticalBlockBorderWrapper"],
.st-key-cvb-main-native > div > [data-testid="stHorizontalBlock"] > [data-testid="column"] [data-testid="stVerticalBlock"],
.st-key-cvb-main-native [data-testid="stElementContainer"]:has(> [data-testid="stHorizontalBlock"]) > [data-testid="stHorizontalBlock"] > [data-testid="column"] > div,
.st-key-cvb-main-native [data-testid="stElementContainer"]:has(> [data-testid="stHorizontalBlock"]) > [data-testid="stHorizontalBlock"] > [data-testid="column"] [data-testid="stElementContainer"],
.st-key-cvb-main-native [data-testid="stElementContainer"]:has(> [data-testid="stHorizontalBlock"]) > [data-testid="stHorizontalBlock"] > [data-testid="column"] [data-testid="stVerticalBlockBorderWrapper"],
.st-key-cvb-main-native [data-testid="stElementContainer"]:has(> [data-testid="stHorizontalBlock"]) > [data-testid="stHorizontalBlock"] > [data-testid="column"] [data-testid="stVerticalBlock"] {{
  padding: 0 !important;
  margin: 0 !important;
  border: 0 !important;
  width: 100% !important;
  max-width: 100% !important;
}}
.st-key-cvb-middle-scroll-native {{
  background:{middle_panel_bg};
  border:none;
  border-radius:0;
  padding:0 0 8px 8px !important;
  margin:0 !important;
  height: var(--cvb-workspace-h) !important;
  max-height: var(--cvb-workspace-h) !important;
  min-height: 0 !important;
  overflow-y: auto !important;
  overflow-x: hidden !important;
  scrollbar-gutter: auto !important;
  scrollbar-width: thin !important;
  scrollbar-color: {scroll_thumb} {scroll_track} !important;
}}
.st-key-cvb-right-scroll-native {{
  background:{right_panel_bg};
  border-left:1px solid {border};
  border-top:none;
  border-right:none;
  border-bottom:none;
  border-radius:0;
  padding:0 0 8px 0 !important;
  margin:0 !important;
  height: var(--cvb-workspace-h) !important;
  max-height: var(--cvb-workspace-h) !important;
  min-height: 0 !important;
  overflow-y: auto !important;
  overflow-x: hidden !important;
  position: relative !important;
  scrollbar-gutter: unset !important;
  scrollbar-width: thin !important;
  scrollbar-color: {scroll_thumb} {scroll_track} !important;
  box-sizing: border-box !important;
}}
.st-key-cvb-left-scroll-native {{
  background:{left_panel_bg};
  border-right:1px solid {border};
  border-left:none;
  border-top:none;
  border-bottom:none;
  border-radius:0;
  padding:0 0 16px 16px !important;
  margin:0 !important;
  height: var(--cvb-workspace-h) !important;
  max-height: var(--cvb-workspace-h) !important;
  min-height: 0 !important;
  overflow-y: auto !important;
  overflow-x: hidden !important;
  scrollbar-gutter: auto !important;
  scrollbar-width: thin !important;
  scrollbar-color: {scroll_thumb} {scroll_track} !important;
}}
.st-key-cvb-left-scroll-native .cvb-rail-heading {{
  font-size: 12px !important;
  font-weight: 600 !important;
  font-family: Poppins, Montserrat, system-ui, sans-serif !important;
  letter-spacing: 0.08em !important;
  text-transform: uppercase !important;
  color: {rail_heading_color} !important;
  margin: 0 0 16px 0 !important;
  padding: 0 !important;
  line-height: 1.45 !important;
  display: flex !important;
  align-items: center !important;
  gap: 10px !important;
  position: relative !important;
  z-index: 2 !important;
  clear: both !important;
}}
.st-key-cvb-left-scroll-native > [data-testid="stVerticalBlock"] > div:first-child .cvb-rail-heading {{
  margin-top: 0 !important;
}}
.st-key-cvb-left-scroll-native .cvb-rail-heading-icon {{
  width: 14px !important;
  height: 14px !important;
  line-height: 0 !important;
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  color: {rail_heading_color} !important;
}}
.st-key-cvb-left-scroll-native .cvb-rail-heading-icon svg {{
  width: 14px !important;
  height: 14px !important;
}}
.st-key-cvb-left-scroll-native > [data-testid="stVerticalBlock"],
.st-key-cvb-middle-scroll-native > [data-testid="stVerticalBlock"],
.st-key-cvb-right-scroll-native > [data-testid="stVerticalBlock"] {{
  min-height: 0 !important;
  height: 100% !important;
  max-height: 100% !important;
  overflow-y: auto !important;
  overflow-x: hidden !important;
  margin: 0 !important;
  padding: 0 !important;
  gap: 0 !important;
  row-gap: 0 !important;
}}
.st-key-cvb-left-scroll-native > [data-testid="stLayoutWrapper"],
.st-key-cvb-middle-scroll-native > [data-testid="stLayoutWrapper"],
.st-key-cvb-right-scroll-native > [data-testid="stLayoutWrapper"],
.st-key-cvb-left-scroll-native > [data-testid="stElementContainer"],
.st-key-cvb-middle-scroll-native > [data-testid="stElementContainer"],
.st-key-cvb-right-scroll-native > [data-testid="stElementContainer"] {{
  margin: 0 !important;
  padding: 0 !important;
}}
.st-key-cvb-left-scroll-native > [data-testid="stVerticalBlock"] {{
  padding-right: 8px !important;
}}
.st-key-cvb-middle-scroll-native > [data-testid="stVerticalBlock"] {{
  padding-right: 8px !important;
}}
.st-key-cvb-right-scroll-native > [data-testid="stVerticalBlock"] {{
  padding-left: 8px !important;
  padding-right: 0 !important;
}}
.st-key-cvb-left-scroll-native::-webkit-scrollbar,
.st-key-cvb-middle-scroll-native::-webkit-scrollbar,
.st-key-cvb-right-scroll-native::-webkit-scrollbar {{
  width: 6px !important;
  height: 6px !important;
}}
.st-key-cvb-left-scroll-native::-webkit-scrollbar-track,
.st-key-cvb-middle-scroll-native::-webkit-scrollbar-track,
.st-key-cvb-right-scroll-native::-webkit-scrollbar-track {{
  background: {scroll_track} !important;
  border-radius: 8px !important;
}}
.st-key-cvb-left-scroll-native::-webkit-scrollbar-thumb,
.st-key-cvb-middle-scroll-native::-webkit-scrollbar-thumb,
.st-key-cvb-right-scroll-native::-webkit-scrollbar-thumb {{
  background: {scroll_thumb} !important;
  border-radius: 8px !important;
}}
.st-key-cvb-left-scroll-native::-webkit-scrollbar-thumb:hover,
.st-key-cvb-middle-scroll-native::-webkit-scrollbar-thumb:hover,
.st-key-cvb-right-scroll-native::-webkit-scrollbar-thumb:hover {{
  background: {scroll_thumb_hover} !important;
}}
.st-key-cvb-left-scroll-native > [data-testid="stVerticalBlock"]::-webkit-scrollbar,
.st-key-cvb-middle-scroll-native > [data-testid="stVerticalBlock"]::-webkit-scrollbar,
.st-key-cvb-right-scroll-native > [data-testid="stVerticalBlock"]::-webkit-scrollbar {{
  width: 6px !important;
  height: 6px !important;
}}
.st-key-cvb-left-scroll-native > [data-testid="stVerticalBlock"]::-webkit-scrollbar-track,
.st-key-cvb-middle-scroll-native > [data-testid="stVerticalBlock"]::-webkit-scrollbar-track,
.st-key-cvb-right-scroll-native > [data-testid="stVerticalBlock"]::-webkit-scrollbar-track {{
  background: {scroll_track} !important;
  border-radius: 8px !important;
}}
.st-key-cvb-left-scroll-native > [data-testid="stVerticalBlock"]::-webkit-scrollbar-thumb,
.st-key-cvb-middle-scroll-native > [data-testid="stVerticalBlock"]::-webkit-scrollbar-thumb,
.st-key-cvb-right-scroll-native > [data-testid="stVerticalBlock"]::-webkit-scrollbar-thumb {{
  background: {scroll_thumb} !important;
  border-radius: 8px !important;
}}
.st-key-cvb-left-scroll-native > [data-testid="stVerticalBlock"]::-webkit-scrollbar-thumb:hover,
.st-key-cvb-middle-scroll-native > [data-testid="stVerticalBlock"]::-webkit-scrollbar-thumb:hover,
.st-key-cvb-right-scroll-native > [data-testid="stVerticalBlock"]::-webkit-scrollbar-thumb:hover {{
  background: {scroll_thumb_hover} !important;
}}
/* Custom section cards replaced st.expander; chevron is rendered as a plain
   st.button so no DOM hiding is needed. */

/* ─── Custom section card (CVReviewer-style: icon+label LEFT, chevron RIGHT) ─── */
/* Outer card */
.st-key-cvb-section-personal,
.st-key-cvb-section-summary,
.st-key-cvb-section-experience,
.st-key-cvb-section-education,
.st-key-cvb-section-skills,
.st-key-cvb-section-projects,
.st-key-cvb-section-languages,
.st-key-cvb-section-certifications,
.st-key-cvb-section-interests {{
  background: {expander_card_bg} !important;
  border: 1px solid {expander_border} !important;
  border-radius: 14px !important;
  margin: 0 0 12px !important;
  overflow: hidden !important;
  box-shadow: {card_shadow} !important;
}}
/* Header/add/chevron styling is centralized in _inject_middle_section_exact_css().
   Keeping only one source of truth prevents size drift and cross-rule conflicts. */
/* Content area — white, with consistent padding */
[class*="st-key-cvb-section-content-"] {{
  background: {expander_content_bg} !important;
  padding: 14px 18px 18px !important;
  margin: 0 !important;
}}

.st-key-cvb-middle-scroll-native [data-testid="InputInstructions"],
.st-key-cvb-middle-scroll-native [data-testid="stTextInputInstructions"],
.st-key-cvb-middle-scroll-native [data-testid="stTextAreaInstructions"] {{
  display: none !important;
}}
/* Input / textarea / select — wrapper gets the visible border & background */
.st-key-cvb-middle-scroll-native div[data-baseweb="input"],
.st-key-cvb-middle-scroll-native div[data-baseweb="textarea"],
.st-key-cvb-middle-scroll-native div[data-baseweb="select"] > div {{
  border: 1.5px solid {field_border} !important;
  background: {field_bg} !important;
  border-radius: 8px !important;
  min-height: 42px !important;
  transition: border-color .15s ease, box-shadow .15s ease, background .15s ease !important;
  box-shadow: none !important;
}}
/* Inner input/textarea element — transparent so wrapper shows through */
.st-key-cvb-middle-scroll-native div[data-baseweb="input"] input,
.st-key-cvb-middle-scroll-native div[data-baseweb="textarea"] textarea {{
  background: transparent !important;
  border: none !important;
  outline: none !important;
  color: {field_text} !important;
  caret-color: {field_focus_border} !important;
  -webkit-text-fill-color: {field_text} !important;
  font-size: 14px !important;
  padding: 8px 12px !important;
}}
.st-key-cvb-middle-scroll-native div[data-baseweb="textarea"] textarea {{
  min-height: 86px !important;
}}
/* Focus: blue border + soft glow on wrapper, white background */
.st-key-cvb-middle-scroll-native div[data-baseweb="input"]:focus-within,
.st-key-cvb-middle-scroll-native div[data-baseweb="textarea"]:focus-within {{
  border-color: {field_focus_border} !important;
  box-shadow: {field_focus_ring} !important;
  background: {field_focus_bg} !important;
}}
/* Placeholder */
.st-key-cvb-middle-scroll-native div[data-baseweb="input"] input::placeholder,
.st-key-cvb-middle-scroll-native div[data-baseweb="textarea"] textarea::placeholder {{
  color: #94a3b8 !important;
  opacity: 1 !important;
}}
/* Field labels */
.st-key-cvb-middle-scroll-native .stTextInput label,
.st-key-cvb-middle-scroll-native .stTextArea label,
.st-key-cvb-middle-scroll-native .stSelectbox label,
.st-key-cvb-middle-scroll-native .stDateInput label {{
  font-size: 13px !important;
  font-weight: 500 !important;
  color: {label_color} !important;
  margin-bottom: 3px !important;
}}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-link-field-"] {{
  position: relative;
}}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-link-field-"] input {{
  padding-right: 42px !important;
}}
.st-key-cvb-middle-scroll-native [class*="st-key-cvb-link-url-"] {{
  position: absolute !important;
  left: -10000px !important;
  top: auto !important;
  width: 1px !important;
  height: 1px !important;
  overflow: hidden !important;
  opacity: 0 !important;
  pointer-events: none !important;
}}
.st-key-cvb-middle-scroll-native .cvb-inline-link {{
  position: absolute;
  right: 10px;
  top: 50%;
  transform: translateY(-50%);
  width: 26px;
  height: 26px;
  border-radius: 6px;
  border: 1px solid {field_border};
  background: {field_bg};
  color: {field_text} !important;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  text-decoration: none !important;
  font-size: 14px;
  line-height: 1;
  z-index: 3;
  cursor: pointer;
}}
.st-key-cvb-middle-scroll-native .cvb-inline-link:hover {{
  border-color: {field_focus_border};
  background: {field_focus_bg};
  box-shadow: {field_focus_ring};
}}
.st-key-cvb-middle-scroll-native .cvb-inline-link.cvb-inline-link-active {{
  border-color: {field_focus_border};
  color: {field_focus_border} !important;
}}
.cvb-link-popover {{
  position: fixed;
  z-index: 10020;
  width: min(360px, calc(100vw - 24px));
  max-width: calc(100vw - 24px);
  padding: 14px;
  border-radius: 14px;
  border: 1px solid {field_border};
  background: {expander_card_bg};
  box-shadow: 0 18px 40px rgba(15, 23, 42, 0.34);
}}
.cvb-link-popover-title {{
  font-size: 13px;
  font-weight: 700;
  color: {label_color};
  margin-bottom: 9px;
}}
.cvb-link-popover-row {{
  display: flex;
  align-items: center;
  gap: 10px;
}}
.cvb-link-popover-input {{
  flex: 1;
  height: 42px;
  border-radius: 10px;
  border: 1px solid {field_border};
  background: {field_bg};
  color: {field_text};
  font-size: 14px;
  padding: 0 12px;
  outline: none;
}}
.cvb-link-popover-input:focus {{
  border-color: {field_focus_border};
  box-shadow: {field_focus_ring};
}}
.cvb-link-popover-save {{
  width: 42px;
  height: 42px;
  border-radius: 10px;
  border: 1px solid {field_focus_border};
  background: {field_focus_bg};
  color: {field_focus_border};
  font-size: 22px;
  font-weight: 800;
  line-height: 1;
  cursor: pointer;
}}
.cvb-link-popover-save:hover {{
  filter: brightness(1.03);
}}
.st-key-cvb-middle-scroll-native .stButton button,
.st-key-cvb-middle-scroll-native .stDownloadButton button {{
  height: 42px !important;
  min-height: 42px !important;
  border-radius: 12px !important;
  font-size: 14px !important;
  font-weight: 600 !important;
}}
/* Header/add/chevron styling is defined only in _inject_middle_section_exact_css(). */
.cvb-rail-heading {{
  font-size:12px;
  font-weight:600;
  font-family:Poppins,Montserrat,system-ui,sans-serif;
  letter-spacing:0.08em;
  color:{rail_heading_color};
  text-transform:uppercase;
  margin:6px 0 16px;
  padding:0;
  display:flex;
  align-items:center;
  gap:10px;
  line-height:1.45;
  position:relative;
  z-index:2;
  clear:both;
}}
/* Newer Streamlit wraps a heading's content in a <span>; give it the heading's layout so
   the icon keeps its gap. */
.cvb-rail-heading > span:has(> .cvb-rail-heading-icon) {{
  display:flex;
  align-items:center;
  gap:10px;
}}
.cvb-rail-divider {{
  border-top:1px solid {rail_divider};
  margin:16px 0 16px;
}}
.cvb-rail-heading-icon {{
  width:14px;
  height:14px;
  display:inline-flex;
  align-items:center;
  justify-content:center;
  line-height:0;
}}
.cvb-rail-heading-icon svg {{
  width:14px;
  height:14px;
}}

/* All relay-driven hidden buttons are grouped inside .st-key-cvb-hidden-buttons.
   Collapsing the single container to 0-height takes them out of the flow entirely.
   JS .click() still fires through position:absolute + overflow:hidden. */
.st-key-cvb-left-scroll-native .st-key-cvb-hidden-buttons {{
  position: absolute !important;
  width: 1px !important;
  height: 1px !important;
  overflow: hidden !important;
  opacity: 0 !important;
  pointer-events: none !important;
}}
/* Section-list custom component iframe — full width, no extra margin */
.st-key-cvb-left-scroll-native [data-testid="stCustomComponentV1"] {{
  width: 100% !important;
  margin: 0 0 8px 0 !important;
  padding: 0 !important;
  display: block !important;
  position: relative !important;
  z-index: 1 !important;
}}

.st-key-cvb-style-section-native {{
  display: flex !important;
  flex-direction: column !important;
  gap: 14px !important;
  overflow: visible !important;
}}
.st-key-cvb-style-section-native > [data-testid="stVerticalBlock"] {{
  display: flex !important;
  flex-direction: column !important;
  gap: 14px !important;
  overflow: visible !important;
}}
.st-key-cvb-style-native {{
  padding-top: 4px !important;
}}
.st-key-cvb-style-native > [data-testid="stVerticalBlock"] {{
  display: flex !important;
  flex-direction: column !important;
  gap: 0 !important;
  overflow: visible !important;
}}
.st-key-cvb-style-native [data-testid="stMarkdownContainer"] p {{
  margin-top: 0 !important;
  margin-bottom: 0 !important;
}}
.st-key-cvb-style-native .element-container {{
  margin-bottom: 0 !important;
}}
.st-key-cvb-style-native .st-key-cvb-style-font-native,
.st-key-cvb-style-native .st-key-cvb-style-spacing-native,
.st-key-cvb-style-native .st-key-cvb-style-line-native {{
  margin-bottom: 12px !important;
}}
.st-key-cvb-style-native .st-key-cvb-style-toggles-native {{
  margin-top: 6px !important;
}}

.st-key-cvb-color-dots-native [data-testid="stHorizontalBlock"] {{
  gap: 10px !important;
  row-gap: 10px !important;
  margin: 0 !important;
  align-items: center !important;
}}
.st-key-cvb-style-native .st-key-cvb-color-dots-native {{
  margin-top: 2px !important;
  margin-bottom: 12px !important;
}}
.st-key-cvb-color-dots-native .stButton button {{
  width: 32px !important;
  min-width: 32px !important;
  height: 32px !important;
  min-height: 32px !important;
  border-radius: 50% !important;
  padding: 0 !important;
  color: transparent !important;
  font-size: 0 !important;
  border: 2px solid transparent !important;
}}
{native_dot_css}
.st-key-cvb-color-dots-native .stButton button:hover {{
  transform: scale(1.04);
}}
.st-key-cvb-left-scroll-native .stSlider > div > div {{
  padding-top: 2px !important;
  padding-bottom: 4px !important;
}}
.st-key-cvb-left-scroll-native .stSlider {{
  margin: 2px 0 10px 0 !important;
}}
.st-key-cvb-style-native .stSlider {{
  margin-top: 6px !important;
  margin-bottom: 18px !important;
}}
.st-key-cvb-style-native .stSlider [data-baseweb="slider"] > div:nth-child(1) {{
  height: 6px !important;
  border-radius: 999px !important;
}}
.st-key-cvb-style-native [data-testid="stSlider"] {{
  margin-top: 2px !important;
  margin-bottom: 0 !important;
}}
.st-key-cvb-style-native [data-testid*="ThumbValue"],
.st-key-cvb-style-native [data-testid="stThumbValue"],
.st-key-cvb-style-native [data-testid*="TickBar"],
.st-key-cvb-style-native [data-testid="stTickBar"],
.st-key-cvb-style-native .stSlider [role="tooltip"],
.st-key-cvb-style-native .stSlider output {{
  display: none !important;
}}
.st-key-cvb-left-scroll-native [data-testid*="ThumbValue"],
.st-key-cvb-left-scroll-native [data-testid="stThumbValue"],
.st-key-cvb-left-scroll-native [data-testid*="TickBar"],
.st-key-cvb-left-scroll-native [data-testid="stTickBar"],
.st-key-cvb-left-scroll-native [role="tooltip"],
.st-key-cvb-left-scroll-native .stSlider output {{
  display: none !important;
}}
.st-key-cvb-left-scroll-native .stSlider [role="slider"] {{
  width: 14px !important;
  height: 14px !important;
  background: #0b6fd6 !important;
  border: 2px solid {left_slider_border} !important;
  box-shadow: 0 1px 4px rgba(14, 116, 214, 0.25) !important;
}}
.st-key-cvb-left-scroll-native .stSlider [data-baseweb="slider"] > div:nth-child(1) {{
  height: 4px !important;
}}
.st-key-cvb-left-scroll-native .stCheckbox [data-baseweb="checkbox"] > div:first-child,
.st-key-cvb-left-scroll-native .stToggle [data-baseweb="checkbox"] > div:first-child {{
  border-radius: 999px !important;
}}
.st-key-cvb-left-scroll-native .stCheckbox label,
.st-key-cvb-left-scroll-native .stToggle label {{
  color: {rail_body_text} !important;
  font-size: 14px !important;
}}
.st-key-cvb-left-scroll-native .stToggle {{
  margin-top: 6px !important;
  margin-bottom: 2px !important;
}}
.st-key-cvb-style-native .stToggle {{
  margin-top: 8px !important;
  margin-bottom: 8px !important;
}}
.st-key-cvb-style-native .stToggle [data-baseweb="checkbox"] > div:first-child {{
  min-width: 40px !important;
  height: 24px !important;
}}
.st-key-cvb-preview-tools-native {{
  margin: 0 !important;
  padding: 0 !important;
  position: sticky !important;
  top: 0 !important;
  z-index: 8 !important;
  background: {preview_tools_bg} !important;
}}
.st-key-cvb-preview-tools-native > div,
.st-key-cvb-preview-tools-native [data-testid="stVerticalBlock"],
.st-key-cvb-preview-tools-native [data-testid="stElementContainer"],
.st-key-cvb-preview-tools-native [data-testid="stCustomComponentV1"] {{
  margin: 0 !important;
  padding: 0 !important;
}}
.st-key-cvb-zoom-hidden-buttons {{
  position: absolute !important;
  width: 1px !important;
  height: 1px !important;
  overflow: hidden !important;
  opacity: 0 !important;
  pointer-events: none !important;
}}

/* Final layout overrides (keep last): toolbar vertical centering + remove seam gap */
.st-key-cvb-toolbar-native,
.st-key-cvb-toolbar-native > div,
.st-key-cvb-toolbar-native [data-testid="stVerticalBlock"],
.st-key-cvb-toolbar-native [data-testid="stHorizontalBlock"],
.st-key-cvb-toolbar-native [data-testid="stHorizontalBlock"] > [data-testid="column"],
.st-key-cvb-toolbar-native [data-testid="stHorizontalBlock"] > [data-testid="column"] > div,
.st-key-cvb-toolbar-native [data-testid="stElementContainer"] {{
  margin: 0 !important;
  padding-top: 0 !important;
  padding-bottom: 0 !important;
  align-items: center !important;
}}
.st-key-cvb-toolbar-native [data-testid="stButton"],
.st-key-cvb-toolbar-native [data-testid="stDownloadButton"],
.st-key-cvb-toolbar-native [data-testid="stTextInput"] {{
  margin: 0 !important;
  padding: 0 !important;
}}
.st-key-cvb-toolbar-native [data-testid="stButton"] > div,
.st-key-cvb-toolbar-native [data-testid="stDownloadButton"] > div,
.st-key-cvb-toolbar-native [data-testid="stTextInput"] > div {{
  margin: 0 !important;
  padding: 0 !important;
}}
.st-key-cvb-main-native,
.st-key-cvb-main-native > div,
.st-key-cvb-main-native > [data-testid="stVerticalBlock"],
.st-key-cvb-main-native > [data-testid="stVerticalBlock"] > div,
.st-key-cvb-main-native > [data-testid="stVerticalBlock"] > [data-testid="stElementContainer"] {{
  margin-top: 0 !important;
  padding-top: 0 !important;
}}
.st-key-cvb-page-native [data-testid="stElementContainer"]:has(.st-key-cvb-toolbar-native),
.st-key-cvb-page-native [data-testid="stElementContainer"]:has(.st-key-cvb-main-native) {{
  margin: 0 !important;
  padding: 0 !important;
  display: flex !important;
  flex-direction: column !important;
}}
.st-key-cvb-page-native [data-testid="stElementContainer"]:has(.st-key-cvb-toolbar-native) {{
  flex: 0 0 auto !important;
  min-height: auto !important;
}}
.st-key-cvb-page-native [data-testid="stElementContainer"]:has(.st-key-cvb-main-native) {{
  flex: 1 1 auto !important;
  min-height: 0 !important;
}}
.st-key-cvb-page-native .st-key-cvb-left-scroll-native,
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native,
.st-key-cvb-page-native .st-key-cvb-right-scroll-native {{
  overflow-y: auto !important;
  overflow-x: hidden !important;
  min-height: 0 !important;
}}
.st-key-cvb-page-native .st-key-cvb-left-scroll-native [data-testid="stVerticalBlock"],
.st-key-cvb-page-native .st-key-cvb-middle-scroll-native [data-testid="stVerticalBlock"],
.st-key-cvb-page-native .st-key-cvb-right-scroll-native [data-testid="stVerticalBlock"] {{
  min-height: 0 !important;
}}
.st-key-cvb-left-scroll-native .cvb-rail-heading,
.cvb-rail-heading {{
  margin-top: 0 !important;
}}

/* Toolbar parity pass: equal button height + strict right-cluster alignment */
.st-key-cvb-toolbar-native [data-testid="stHorizontalBlock"] > [data-testid="column"]:last-child > div,
.st-key-cvb-toolbar-native [data-testid="stHorizontalBlock"] > [data-testid="column"]:last-child [data-testid="stVerticalBlock"] {{
  justify-content: flex-end !important;
}}
.st-key-cvb-toolbar-actions-native,
.st-key-cvb-toolbar-actions-native > div,
.st-key-cvb-toolbar-actions-native [data-testid="stVerticalBlock"],
.st-key-cvb-toolbar-actions-native [data-testid="stHorizontalBlock"] {{
  width: 100% !important;
  margin-left: 0 !important;
}}
.st-key-cvb-toolbar-actions-native [data-testid="stHorizontalBlock"] {{
  display: flex !important;
  align-items: center !important;
  justify-content: flex-end !important;
  gap: 0 !important;
}}
.st-key-cvb-toolbar-actions-native [data-testid="stHorizontalBlock"] > [data-testid="column"] {{
  display: flex !important;
  align-items: center !important;
  width: auto !important;
  flex: 0 0 auto !important;
  padding: 0 !important;
  margin: 0 !important;
}}
.st-key-cvb-toolbar-actions-native [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(4) {{
  margin-left: 14px !important;
}}
.st-key-cvb-toolbar-actions-native [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(5) {{
  margin-left: 8px !important;
}}
[data-testid="stElementContainer"].st-key-cvb_toolbar_import [data-testid="stButton"] > button {{
  height: 36px !important;
  min-height: 36px !important;
  max-height: 36px !important;
  width: 96px !important;
  min-width: 96px !important;
  padding: 0 12px !important;
  line-height: 1 !important;
  border-radius: 8px 0 0 8px !important;
}}
[data-testid="stElementContainer"].st-key-cvb_toolbar_backup [data-testid="stButton"] > button {{
  height: 36px !important;
  min-height: 36px !important;
  max-height: 36px !important;
  width: 96px !important;
  min-width: 96px !important;
  padding: 0 12px !important;
  line-height: 1 !important;
  border-radius: 0 !important;
}}
[data-testid="stElementContainer"].st-key-cvb_toolbar_save [data-testid="stButton"] > button {{
  height: 36px !important;
  min-height: 36px !important;
  max-height: 36px !important;
  width: 96px !important;
  min-width: 96px !important;
  padding: 0 12px !important;
  line-height: 1 !important;
  border-radius: 0 8px 8px 0 !important;
}}
[data-testid="stElementContainer"].st-key-cvb_toolbar_download [data-testid="stDownloadButton"] > button {{
  height: 36px !important;
  min-height: 36px !important;
  max-height: 36px !important;
  width: 138px !important;
  min-width: 138px !important;
  max-width: 138px !important;
  line-height: 1 !important;
}}
.st-key-cvb-toolbar-actions-native .cvb-reset-open-native {{
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  height: 36px !important;
  min-height: 36px !important;
  line-height: 1 !important;
  margin: 0 !important;
}}
.st-key-cvb-toolbar-actions-native button p,
.st-key-cvb-toolbar-actions-native button span,
.st-key-cvb-toolbar-actions-native .cvb-reset-open-native {{
  margin: 0 !important;
  line-height: 1 !important;
}}

/* ─────────────────────────────────────────────────────────────────────────────
   NUCLEAR FINAL OVERRIDES (keep last) — beats base_theme.css.tpl button rules.
   These selectors are prefixed with [data-testid="stAppViewContainer"] so they
   have higher specificity than any earlier global button rule.
   ───────────────────────────────────────────────────────────────────────────── */

/* ── META GROUP (left): Saved chip + Title input displayed INLINE on one row ── */
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-meta-native,
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-meta-native > [data-testid="stVerticalBlock"] {{
  display: flex !important;
  flex-direction: row !important;
  align-items: center !important;
  justify-content: flex-start !important;
  gap: 14px !important;
  flex-wrap: nowrap !important;
  width: 100% !important;
}}
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-meta-native [data-testid="stElementContainer"] {{
  flex: 0 0 auto !important;
  width: auto !important;
  margin: 0 !important;
  padding: 0 !important;
  display: flex !important;
  align-items: center !important;
}}
/* Saved chip wrapper-chain alignment: span lives inside stMarkdown, whose default
   baseline metrics offset it slightly above center vs the text_input next to it.
   Force every wrapper to flex-center the chip so it sits on the same row baseline. */
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-meta-native [data-testid="stElementContainer"]:has(.cvb-saved-ts-native),
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-meta-native [data-testid="stMarkdown"]:has(.cvb-saved-ts-native),
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-meta-native [data-testid="stMarkdownContainer"]:has(.cvb-saved-ts-native) {{
  display: flex !important;
  flex-direction: row !important;
  align-items: center !important;
  justify-content: flex-start !important;
  height: 40px !important;
  min-height: 40px !important;
  margin: 0 !important;
  padding: 0 !important;
  line-height: 1 !important;
}}
[data-testid="stAppViewContainer"] .cvb-saved-ts-native {{
  align-self: center !important;
  vertical-align: middle !important;
  margin: 0 !important;
}}
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-meta-native .st-key-cvb_toolbar_title_native {{
  flex: 0 0 280px !important;
  width: 280px !important;
  min-width: 280px !important;
  max-width: 280px !important;
}}
[data-testid="stAppViewContainer"] .cvb-saved-ts-native {{
  margin: 0 !important;
}}
/* Two-column outer layout: meta-left | actions-right.
   Actions hug the right edge of the page (matches CVReviewer's placement — their Reset
   button sits ~60px from viewport right edge). Toolbar's natural 20px right padding +
   page padding already gives that breathing room, so no extra padding-right is needed here.
   ⚠️ Streamlit renamed data-testid="column" → "stColumn" in newer versions, so we target BOTH.
   Without the "stColumn" variant, none of these rules apply on current Streamlit, which was
   the silent blocker preventing the layout/padding/alignment changes from taking effect. */
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-native [data-testid="stHorizontalBlock"] > [data-testid="column"]:last-child,
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-native [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:last-child {{
  display: flex !important;
  justify-content: flex-end !important;
  align-items: center !important;
  padding-right: 0 !important;
}}
/* Also nudge the meta group inward from the left edge for visual balance */
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-native [data-testid="stHorizontalBlock"] > [data-testid="column"]:first-child,
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-native [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-child {{
  padding-left: 8px !important;
}}

/* Comfortable spacing between flat buttons */
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stHorizontalBlock"] {{
  gap: 4px !important;
  column-gap: 4px !important;
  row-gap: 0 !important;
}}
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stHorizontalBlock"] > [data-testid="column"],
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{
  margin: 0 !important;
  padding: 0 !important;
  flex: 0 0 auto !important;
  width: auto !important;
}}
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"],
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stButton"],
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stDownloadButton"] {{
  margin: 0 !important;
  padding: 0 !important;
}}
/* Extra breathing room before Download PDF (the primary CTA) and Reset */
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(4),
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(4) {{
  margin-left: 10px !important;
}}
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(5),
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(5) {{
  margin-left: 6px !important;
}}

/* ── FLAT TEXT+ICON BUTTONS (CVReviewer style): Import / Backup / Save ──
   No borders, no card backgrounds; subtle pill highlight on hover only. */
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"].st-key-cvb_toolbar_import button,
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"].st-key-cvb_toolbar_backup button,
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"].st-key-cvb_toolbar_save button {{
  height: 40px !important;
  min-height: 40px !important;
  max-height: 40px !important;
  width: auto !important;
  min-width: 0 !important;
  max-width: none !important;
  padding: 0 14px !important;
  background: transparent !important;
  background-color: transparent !important;
  border: 0 !important;
  border-top: 0 !important;
  border-right: 0 !important;
  border-bottom: 0 !important;
  border-left: 0 !important;
  border-radius: 8px !important;
  -webkit-border-radius: 8px !important;
  color: #6b7280 !important;
  font-size: 14px !important;
  font-weight: 500 !important;
  line-height: 1 !important;
  letter-spacing: 0 !important;
  box-shadow: none !important;
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  gap: 8px !important;
  cursor: pointer !important;
  transition: background-color .16s ease, color .16s ease !important;
}}
/* Bigger Lucide-style icons (18px) to match CVReviewer */
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"].st-key-cvb_toolbar_import button::before,
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"].st-key-cvb_toolbar_backup button::before,
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"].st-key-cvb_toolbar_save button::before {{
  width: 18px !important;
  height: 18px !important;
  margin-right: 0 !important;
  -webkit-mask-size: 18px 18px !important;
  mask-size: 18px 18px !important;
  background-color: currentColor !important;
}}
/* Lucide "upload" — up-arrow into open tray */
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"].st-key-cvb_toolbar_import button::before {{
  -webkit-mask-image: url("data:image/svg+xml;utf8,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4'/%3E%3Cpolyline points='17 8 12 3 7 8'/%3E%3Cline x1='12' x2='12' y1='3' y2='15'/%3E%3C/svg%3E") !important;
  mask-image: url("data:image/svg+xml;utf8,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4'/%3E%3Cpolyline points='17 8 12 3 7 8'/%3E%3Cline x1='12' x2='12' y1='3' y2='15'/%3E%3C/svg%3E") !important;
}}
/* Lucide "file-text" — document with text lines */
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"].st-key-cvb_toolbar_backup button::before {{
  -webkit-mask-image: url("data:image/svg+xml;utf8,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z'/%3E%3Cpolyline points='14 2 14 8 20 8'/%3E%3Cline x1='16' x2='8' y1='13' y2='13'/%3E%3Cline x1='16' x2='8' y1='17' y2='17'/%3E%3Cline x1='10' x2='8' y1='9' y2='9'/%3E%3C/svg%3E") !important;
  mask-image: url("data:image/svg+xml;utf8,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z'/%3E%3Cpolyline points='14 2 14 8 20 8'/%3E%3Cline x1='16' x2='8' y1='13' y2='13'/%3E%3Cline x1='16' x2='8' y1='17' y2='17'/%3E%3Cline x1='10' x2='8' y1='9' y2='9'/%3E%3C/svg%3E") !important;
}}
/* Lucide "save" — floppy disk */
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"].st-key-cvb_toolbar_save button::before {{
  -webkit-mask-image: url("data:image/svg+xml;utf8,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z'/%3E%3Cpolyline points='17 21 17 13 7 13 7 21'/%3E%3Cpolyline points='7 3 7 8 15 8'/%3E%3C/svg%3E") !important;
  mask-image: url("data:image/svg+xml;utf8,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z'/%3E%3Cpolyline points='17 21 17 13 7 13 7 21'/%3E%3Cpolyline points='7 3 7 8 15 8'/%3E%3C/svg%3E") !important;
}}
/* Hover: subtle pill */
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"].st-key-cvb_toolbar_import button:hover,
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"].st-key-cvb_toolbar_backup button:hover {{
  background: {toolbar_hover_bg} !important;
  background-color: {toolbar_hover_bg} !important;
  border: 0 !important;
  color: {toolbar_hover_color} !important;
}}
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"].st-key-cvb_toolbar_save button:hover {{
  background: {toolbar_save_hover_bg} !important;
  background-color: {toolbar_save_hover_bg} !important;
  border: 0 !important;
  color: {toolbar_save_hover_color} !important;
}}
/* Button text/children inherit color, no bg of their own */
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"].st-key-cvb_toolbar_import button *,
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"].st-key-cvb_toolbar_backup button *,
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"].st-key-cvb_toolbar_save button * {{
  background: transparent !important;
  background-color: transparent !important;
  color: inherit !important;
}}

/* ── Download PDF: primary blue CTA (CVReviewer style: vibrant blue, larger icon) ──
   Covers BOTH variants:
   - cvb_toolbar_download         → real download button (PDF bytes ready)
   - cvb_toolbar_download_prepare → "Prepare PDF" button (lazy generation fallback)
   Both must look identical so the toolbar is visually stable regardless of cache state. */
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"].st-key-cvb_toolbar_download button,
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"].st-key-cvb_toolbar_download_prepare button {{
  height: 40px !important;
  min-height: 40px !important;
  max-height: 40px !important;
  width: auto !important;
  min-width: 150px !important;
  max-width: none !important;
  padding: 0 18px !important;
  background: #2563eb !important;
  background-color: #2563eb !important;
  border: 0 !important;
  border-radius: 8px !important;
  color: #ffffff !important;
  font-size: 14px !important;
  font-weight: 600 !important;
  line-height: 1 !important;
  letter-spacing: 0 !important;
  box-shadow: 0 1px 2px rgba(37, 99, 235, 0.18) !important;
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  gap: 8px !important;
  cursor: pointer !important;
  transition: background-color .16s ease, box-shadow .16s ease !important;
}}
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"].st-key-cvb_toolbar_download button *,
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"].st-key-cvb_toolbar_download_prepare button * {{
  color: #ffffff !important;
  background: transparent !important;
}}
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"].st-key-cvb_toolbar_download button::before,
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"].st-key-cvb_toolbar_download_prepare button::before {{
  content: "" !important;
  display: inline-flex !important;
  width: 18px !important;
  height: 18px !important;
  margin-right: 0 !important;
  background-color: #ffffff !important;
  -webkit-mask-repeat: no-repeat !important;
  -webkit-mask-position: center !important;
  -webkit-mask-size: 18px 18px !important;
  mask-repeat: no-repeat !important;
  mask-position: center !important;
  mask-size: 18px 18px !important;
  -webkit-mask-image: url("data:image/svg+xml;utf8,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4'/%3E%3Cpolyline points='7 10 12 15 17 10'/%3E%3Cline x1='12' x2='12' y1='15' y2='3'/%3E%3C/svg%3E") !important;
  mask-image: url("data:image/svg+xml;utf8,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4'/%3E%3Cpolyline points='7 10 12 15 17 10'/%3E%3Cline x1='12' x2='12' y1='15' y2='3'/%3E%3C/svg%3E") !important;
}}
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"].st-key-cvb_toolbar_download button:hover,
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"].st-key-cvb_toolbar_download_prepare button:hover {{
  background: #1d4ed8 !important;
  background-color: #1d4ed8 !important;
  border: 0 !important;
  box-shadow: 0 2px 6px rgba(37, 99, 235, 0.32) !important;
}}

/* ── Reset: flat text+icon (matches Import/Backup/Save) with red hover ──
   The Reset element is an HTML <div role='button'> rendered inside stMarkdown,
   while Import/Backup/Save are <button> inside stButton. Those two wrapper chains
   align children differently by default, which pushes Reset a few pixels lower than
   the row. The parent-chain rule below forces Reset's wrappers to flex-center-align
   so it sits on the same baseline as the buttons. */
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stElementContainer"]:has(.cvb-reset-open-native),
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stMarkdown"]:has(.cvb-reset-open-native),
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native [data-testid="stMarkdownContainer"]:has(.cvb-reset-open-native) {{
  display: flex !important;
  flex-direction: row !important;
  align-items: center !important;
  justify-content: center !important;
  height: 40px !important;
  min-height: 40px !important;
  margin: 0 !important;
  padding: 0 !important;
  line-height: 1 !important;
}}
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native .cvb-reset-open-native {{
  height: 40px !important;
  min-height: 40px !important;
  padding: 0 14px !important;
  margin: 0 !important;
  background: transparent !important;
  background-color: transparent !important;
  border: 0 !important;
  border-radius: 8px !important;
  color: #6b7280 !important;
  font-size: 14px !important;
  font-weight: 500 !important;
  line-height: 1 !important;
  letter-spacing: 0 !important;
  box-shadow: none !important;
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  gap: 8px !important;
  vertical-align: middle !important;
  align-self: center !important;
  cursor: pointer !important;
  transition: background-color .16s ease, color .16s ease !important;
}}
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native .cvb-reset-open-native::before {{
  width: 18px !important;
  height: 18px !important;
  background-color: currentColor !important;
  -webkit-mask-size: 18px 18px !important;
  mask-size: 18px 18px !important;
}}
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native .cvb-reset-open-native:hover,
[data-testid="stAppViewContainer"] .st-key-cvb-toolbar-actions-native .cvb-reset-open-native:focus-visible {{
  background: {reset_hover_bg} !important;
  background-color: {reset_hover_bg} !important;
  border: 0 !important;
  color: {reset_hover_color} !important;
}}
</style>""",
        unsafe_allow_html=True,
    )
