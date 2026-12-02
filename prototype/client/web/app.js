if (!window.APP_CONFIG) {
  document.body.innerHTML =
    '<p style="color:#E50914;padding:2rem;font-family:sans-serif">' +
    'config.js not found — run setup.sh first.</p>';
}

var currentSession = null;
var hls            = null;
var onEnded        = null;

var userSelect = document.getElementById('user-select');
var catalogEl  = document.getElementById('catalog');
var modal      = document.getElementById('modal');
var player     = document.getElementById('player');
var toastEl    = document.getElementById('toast');

document.getElementById('modal-close').addEventListener('click', closeModal);
document.getElementById('modal-backdrop').addEventListener('click', closeModal);

fetch('catalog.json')
  .then(function(r) { return r.json(); })
  .then(renderCatalog)
  .catch(function(err) { showToast('Failed to load catalog: ' + err.message); });

function renderCatalog(catalog) {
  catalogEl.innerHTML = catalog.map(function(item) {
    return (
      '<div class="card" data-id="' + item.id + '" data-title="' + item.title + '">' +
        '<img src="thumbnails/' + item.id + '.jpg" alt="' + item.title + '" loading="lazy"' +
             ' onerror="this.style.background=\'#2c2c2c\'">' +
        '<div class="card-info">' +
          '<div class="card-title">' + item.title + '</div>' +
          '<div class="card-year">' + item.year + '</div>' +
        '</div>' +
      '</div>'
    );
  }).join('');

  catalogEl.querySelectorAll('.card').forEach(function(card) {
    card.addEventListener('click', function() {
      startPlayback(card.dataset.id, card.dataset.title);
    });
  });
}

function startPlayback(videoId, title) {
  var userId = userSelect.value;
  var apiUrl = window.APP_CONFIG.apiUrl;

  fetch(apiUrl + '/playback', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ userId: userId, videoId: videoId }),
  })
    .then(function(res) {
      return res.json().then(function(data) { return { ok: res.ok, data: data }; });
    })
    .then(function(r) {
      if (!r.ok) {
        showToast(r.data.error || 'HTTP error');
        return;
      }
      currentSession = { sessionId: r.data.sessionId, apiUrl: apiUrl };
      openModal(r.data.manifestUrl, title);
    })
    .catch(function(err) { showToast('Network error: ' + err.message); });
}

function openModal(manifestUrl, title) {
  modal.classList.remove('hidden');
  document.title = 'StreamFlix — ' + title;

  if (hls) { hls.destroy(); hls = null; }
  if (onEnded) { player.removeEventListener('ended', onEnded); }
  onEnded = function() { endSession(); };
  player.addEventListener('ended', onEnded);

  if (typeof Hls !== 'undefined' && Hls.isSupported()) {
    hls = new Hls();
    hls.loadSource(manifestUrl);
    hls.attachMedia(player);
    hls.on(Hls.Events.MANIFEST_PARSED, function() { player.play(); });
    hls.on(Hls.Events.ERROR, function(event, data) {
      if (data.fatal) showToast('Playback error — check that HLS files are uploaded.');
    });
  } else if (player.canPlayType('application/vnd.apple.mpegurl')) {
    // Native HLS (Safari)
    player.src = manifestUrl;
    player.play();
  } else {
    showToast('HLS is not supported in this browser.');
  }
}

function closeModal() {
  endSession(); // compute percentWatched before the player is reset
  modal.classList.add('hidden');
  document.title = 'StreamFlix';

  if (hls) { hls.destroy(); hls = null; }
  if (onEnded) { player.removeEventListener('ended', onEnded); onEnded = null; }

  player.pause();
  player.removeAttribute('src');
  player.load();
}

function endSession() {
  if (!currentSession) return;
  var sessionId = currentSession.sessionId;
  var apiUrl    = currentSession.apiUrl;
  currentSession = null;

  var pct = (player.duration > 0 && isFinite(player.duration))
    ? Math.round((player.currentTime / player.duration) * 100)
    : 0;

  fetch(apiUrl + '/playback/' + sessionId + '/end', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ percentWatched: pct }),
  }).catch(function() {});
}

function showToast(msg) {
  toastEl.textContent = msg;
  toastEl.classList.remove('hidden');
  clearTimeout(toastEl._t);
  toastEl._t = setTimeout(function() { toastEl.classList.add('hidden'); }, 4000);
}
