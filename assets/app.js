(function () {
  function esc(s) { var d = document.createElement('div'); d.textContent = String(s == null ? '' : s); return d.innerHTML; }
  var PARTY = { D: 'Democratic', R: 'Republican' };
  var ORDER = ['D', 'R'];
  var PAGE = 20;

  function getJSON(url) { return fetch(url).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); }); }

  function fmtDate(v) {
    if (!v) return 'Date not listed';
    var d = new Date(v.length > 10 ? v + ':00' : v + 'T12:00:00');
    if (isNaN(d)) return v;
    return d.toLocaleDateString('en-US', { year: 'numeric', month: 'long', day: 'numeric' });
  }

  function partyRows(p) {
    if (!p) return '';
    var keys = Object.keys(p).sort(function (a, b) {
      var ia = ORDER.indexOf(a), ib = ORDER.indexOf(b);
      if (ia < 0) ia = 99; if (ib < 0) ib = 99;
      return ia === ib ? (a < b ? -1 : 1) : ia - ib;
    });
    var out = '<table class="party"><thead><tr><th scope="col">Party</th><th scope="col">Aye</th><th scope="col">No</th><th scope="col">Not voting</th></tr></thead><tbody>';
    keys.forEach(function (k) {
      var c = p[k];
      out += '<tr><th scope="row">' + esc(PARTY[k] || (k === '?' ? 'Not listed' : k)) + '</th><td>' + esc(c.aye) + '</td><td>' + esc(c.no) + '</td><td>' + esc(c.nv) + '</td></tr>';
    });
    return out + '</tbody></table>';
  }

  function card(v) {
    var h = '<article class="card"><p class="meta">' + esc(v.house) + ' vote ' + esc(v.number) + ' &middot; ' + esc(fmtDate(v.date || v.posted)) + '</p>';
    h += '<h3>' + esc(v.label || v.bill) + (v.title ? ': ' + esc(v.title) : '') + '</h3>';
    h += '<p class="muted">Question: ' + esc(v.question || 'Not listed') + (v.author ? ' &middot; Author: ' + esc(v.author) : '') + '</p>';
    h += '<div class="tally"><div><b>' + esc(v.ayes) + '</b><span>Aye</span></div><div><b>' + esc(v.noes) + '</b><span>No</span></div><div><b>' + esc(v.nv) + '</b><span>Not voting</span></div>' + (v.paired != null ? '<div><b>' + esc(v.paired) + '</b><span>Paired</span></div>' : '') + '</div>';
    h += partyRows(v.party);
    if (v.ok === false) h += '<p class="notice">Our count of individual votes did not match the official totals for this vote. Please check the official record.</p>';
    h += '<details data-id="' + esc(v.id) + '"><summary>How each member voted</summary><div class="members" aria-live="polite"></div></details>';
    h += '<p class="links"><a href="' + esc(v.source) + '">Official vote record</a>' + (v.bill_url ? ' <a href="' + esc(v.bill_url) + '">Bill page</a>' : '') + '</p></article>';
    return h;
  }

  function memberLists(rec) {
    var g = { A: [], N: [], NV: [] };
    rec.members.forEach(function (m) { (g[m[2]] || (g[m[2]] = [])).push(m); });
    function list(title, arr) {
      if (!arr || !arr.length) return '';
      return '<h4>' + title + ' (' + arr.length + ')</h4><ul class="names">' + arr.map(function (m) { return '<li>' + esc(m[0]) + (m[1] ? ' <span class="muted">(' + esc(m[1]) + ')</span>' : '') + '</li>'; }).join('') + '</ul>';
    }
    return list('Aye', g.A) + list('No', g.N) + list('Not voting', g.NV);
  }

  document.addEventListener('toggle', function (e) {
    var d = e.target;
    if (!d || d.tagName !== 'DETAILS' || !d.open || d.getAttribute('data-loaded')) return;
    var id = d.getAttribute('data-id'), box = d.querySelector('.members');
    if (!id || !box) return;
    box.textContent = 'Loading...';
    getJSON('data/votes/' + id + '.json').then(function (rec) {
      box.innerHTML = memberLists(rec);
      d.setAttribute('data-loaded', '1');
    }).catch(function () { box.textContent = 'Could not load the member list.'; });
  }, true);

  var recent = document.getElementById('recent');
  var list = document.getElementById('votes');
  var note = document.getElementById('sample-note');

  function stamp(idx) {
    var h1 = document.querySelector('main h1');
    if (!h1 || !idx || !idx.updated) return;
    var p = document.createElement('p');
    p.className = 'muted';
    p.textContent = 'Data last updated ' + idx.updated + '.';
    h1.parentNode.insertBefore(p, h1.nextSibling);
  }

  function fallback() {
    getJSON('data/votes.json').then(function (d) {
      if (note && d.sample) note.hidden = false;
      var html = d.votes.map(function (v) { return card({ house: v.chamber, number: v.number, label: v.bill, title: v.title, question: v.question, ayes: v.ayes, noes: v.noes, nv: v.not_voting, paired: v.paired, source: v.source, id: v.id, party: null }); }).join('');
      if (recent) recent.innerHTML = html;
      if (list) list.innerHTML = html;
    }).catch(function () {
      [recent, list].forEach(function (el) { if (el) el.textContent = 'Could not load vote data.'; });
    });
  }

  function start(idx) {
    stamp(idx);
    var sessions = Object.keys(idx.sessions).sort().reverse();
    var cache = {};
    function load(s) {
      if (cache[s]) return Promise.resolve(cache[s]);
      return getJSON('data/votes-' + s + '.json').then(function (d) { cache[s] = d.votes; return d.votes; });
    }

    if (recent) {
      load(sessions[0]).then(function (votes) {
        recent.innerHTML = votes.slice(0, 8).map(card).join('') + '<p><a class="btn" href="legislature.html">See all votes</a></p>';
      }).catch(function () { recent.textContent = 'Could not load vote data.'; });
    }

    if (list) {
      var q = document.getElementById('q');
      var bar = document.createElement('div');
      bar.className = 'filters';
      var opts = sessions.map(function (s) { return '<option value="' + s + '">' + s + ' session (' + idx.sessions[s].votes + ' votes)</option>'; }).join('');
      bar.innerHTML = '<label>Session <select id="sess">' + opts + '</select></label><label>Chamber <select id="house"><option value="">Both</option><option>Assembly</option><option>Senate</option></select></label>';
      list.parentNode.insertBefore(bar, list);
      var shown = PAGE, votes = [];
      var more = document.createElement('p');
      list.parentNode.appendChild(more);
      function render() {
        var t = q ? q.value.trim().toLowerCase() : '';
        var h = document.getElementById('house').value;
        var items = votes.filter(function (v) {
          if (h && v.house !== h) return false;
          return !t || (v.label + ' ' + v.bill + ' ' + (v.title || '') + ' ' + (v.author || '') + ' ' + (v.question || '')).toLowerCase().indexOf(t) > -1;
        });
        list.innerHTML = items.length ? items.slice(0, shown).map(card).join('') : '<p>No matching votes.</p>';
        more.innerHTML = items.length > shown ? '<button type="button" class="btn" id="more">Show more (' + (items.length - shown) + ' left)</button>' : (items.length ? '<span class="muted">' + items.length + ' votes shown.</span>' : '');
        var b = document.getElementById('more');
        if (b) b.addEventListener('click', function () { shown += PAGE; render(); });
      }
      function pick() {
        list.textContent = 'Loading...';
        load(document.getElementById('sess').value).then(function (v) { votes = v; shown = PAGE; render(); }).catch(function () { list.textContent = 'Could not load vote data.'; });
      }
      document.getElementById('sess').addEventListener('change', pick);
      document.getElementById('house').addEventListener('change', function () { shown = PAGE; render(); });
      if (q) q.addEventListener('input', function () { shown = PAGE; render(); });
      pick();
    }
  }

  getJSON('data/index.json').then(start).catch(fallback);
})();
