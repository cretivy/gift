const tg = window.Telegram?.WebApp;
if (tg) {
  tg.ready();
  tg.expand();
  tg.setHeaderColor("#070910");
  tg.setBackgroundColor("#070910");
}

const SECTORS = [
  { label: "+50 ⭐️", color1: "#FFE347", color2: "#FF8C00", textColor: "#000000" },
  { label: "🍀 Omad", color1: "#1c223b", color2: "#0f1324", textColor: "#FFFFFF" },
  { label: "+15 ⭐️", color1: "#a855f7", color2: "#6d28d9", textColor: "#FFFFFF" },
  { label: "+5 ⭐️", color1: "#fcd34d", color2: "#d97706", textColor: "#000000" },
  { label: "+25 ⭐️", color1: "#fb7185", color2: "#be123c", textColor: "#FFFFFF" },
  { label: "💫 Yana", color1: "#1c223b", color2: "#0f1324", textColor: "#FFFFFF" },
  { label: "+1 ✨", color1: "#34d399", color2: "#059669", textColor: "#000000" },
  { label: "+2 ⭐️", color1: "#38bdf8", color2: "#0284c7", textColor: "#000000" },
];

const MARKET_ITEMS = [
  { id: "bear_15", emoji: "🧸", name: "Ayiqcha Gift", priceLabel: "10 ⭐️ + 15 ✨ LMS" },
  { id: "heart_15", emoji: "💝", name: "Yurakcha Gift", priceLabel: "10 ⭐️ + 15 ✨ LMS" },
  { id: "rose_25", emoji: "🌹", name: "Atirgul Gift", priceLabel: "18 ⭐️ + 20 ✨ LMS" },
  { id: "cake_50", emoji: "🎂", name: "Tort Gift", priceLabel: "38 ⭐️ + 30 ✨ LMS" },
  { id: "bouquet_50", emoji: "💐", name: "Guldasta Gift", priceLabel: "38 ⭐️ + 30 ✨ LMS" },
  { id: "diamond_100", emoji: "💎", name: "Olmos Gift", priceLabel: "80 ⭐️ + 50 ✨ LMS" },
  { id: "coins_pack", emoji: "✨", name: "+3 Lumis (LMS)", priceLabel: "5 ⭐️" },
];

let state = {
  coins: 0,
  stars: 0,
  refLink: "",
  friends: [],
  history: [],
  isSpinning: false,
  currentRotation: 0,
  audioCtx: null,
};

function haptic(type = "light") {
  try {
    if (!tg?.HapticFeedback) return;
    if (type === "success" || type === "error" || type === "warning") {
      tg.HapticFeedback.notificationOccurred(type);
    } else {
      tg.HapticFeedback.impactOccurred(type);
    }
  } catch (_) {}
}

function playTick() {
  try {
    if (!state.audioCtx) {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      state.audioCtx = new AudioCtx();
    }
    const osc = state.audioCtx.createOscillator();
    const gain = state.audioCtx.createGain();
    osc.type = "triangle";
    osc.frequency.setValueAtTime(680, state.audioCtx.currentTime);
    gain.gain.setValueAtTime(0.06, state.audioCtx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, state.audioCtx.currentTime + 0.045);
    osc.connect(gain);
    gain.connect(state.audioCtx.destination);
    osc.start();
    osc.stop(state.audioCtx.currentTime + 0.045);
  } catch (_) {}
}

async function api(path, method = "GET", body = null) {
  const initData = tg?.initData || "";
  const sep = path.includes("?") ? "&" : "?";
  const urlWithFallback = initData ? `${path}${sep}init_data=${encodeURIComponent(initData)}` : path;
  const headers = {
    "Content-Type": "application/json",
    "X-Telegram-Init-Data": initData,
  };
  const res = await fetch(urlWithFallback, {
    method,
    headers,
    body: body ? JSON.stringify(body) : null,
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.detail || "Xatolik yuz berdi");
  }
  return data;
}

function initBulbs() {
  const wrap = document.getElementById("wheel-bulbs");
  if (!wrap) return;
  wrap.innerHTML = "";
  const count = 16;
  for (let i = 0; i < count; i++) {
    const angle = (i / count) * Math.PI * 2;
    const x = 50 + 48.2 * Math.cos(angle);
    const y = 50 + 48.2 * Math.sin(angle);
    const b = document.createElement("div");
    b.className = i % 2 === 0 ? "bulb" : "bulb dim";
    b.style.left = `${x}%`;
    b.style.top = `${y}%`;
    wrap.appendChild(b);
  }
}

setInterval(() => {
  document.querySelectorAll(".bulb").forEach((b) => b.classList.toggle("dim"));
}, 450);

function drawWheel(rotationRad = 0) {
  const canvas = document.getElementById("wheel-canvas");
  const ctx = canvas.getContext("2d");
  const cx = canvas.width / 2;
  const cy = canvas.height / 2;
  const radius = cx - 2;
  const arc = (Math.PI * 2) / SECTORS.length;

  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.save();
  ctx.translate(cx, cy);
  ctx.rotate(rotationRad - Math.PI / 2);

  SECTORS.forEach((sec, i) => {
    const startAngle = i * arc;
    const endAngle = startAngle + arc;
    const mid = startAngle + arc / 2;

    const grad = ctx.createRadialGradient(0, 0, 20, 0, 0, radius);
    grad.addColorStop(0, sec.color2);
    grad.addColorStop(1, sec.color1);

    ctx.beginPath();
    ctx.moveTo(0, 0);
    ctx.arc(0, 0, radius, startAngle, endAngle);
    ctx.closePath();
    ctx.fillStyle = grad;
    ctx.fill();
    ctx.lineWidth = 2.5;
    ctx.strokeStyle = "rgba(255,255,255,0.18)";
    ctx.stroke();

    ctx.save();
    ctx.rotate(mid);
    ctx.textAlign = "right";
    ctx.fillStyle = sec.textColor;
    ctx.font = "800 18px 'Plus Jakarta Sans', sans-serif";
    ctx.fillText(sec.label, radius - 18, 6);
    ctx.restore();
  });

  ctx.restore();
}

function launchConfetti() {
  const canvas = document.getElementById("confetti-canvas");
  const ctx = canvas.getContext("2d");
  canvas.width = window.innerWidth;
  canvas.height = window.innerHeight;

  const colors = ["#FFD700", "#7B61FF", "#2ee59d", "#ffffff", "#ff5c7c"];
  const pieces = Array.from({ length: 90 }, () => ({
    x: Math.random() * canvas.width,
    y: -20 - Math.random() * 120,
    w: 6 + Math.random() * 6,
    h: 8 + Math.random() * 6,
    vx: (Math.random() - 0.5) * 4,
    vy: 3 + Math.random() * 5,
    rot: Math.random() * Math.PI * 2,
    vrot: (Math.random() - 0.5) * 0.2,
    color: colors[Math.floor(Math.random() * colors.length)],
  }));

  let frame = 0;
  function tick() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    pieces.forEach((p) => {
      p.x += p.vx;
      p.y += p.vy;
      p.rot += p.vrot;
      ctx.save();
      ctx.translate(p.x, p.y);
      ctx.rotate(p.rot);
      ctx.fillStyle = p.color;
      ctx.fillRect(-p.w / 2, -p.h / 2, p.w, p.h);
      ctx.restore();
    });
    frame++;
    if (frame < 130) {
      requestAnimationFrame(tick);
    } else {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
    }
  }
  requestAnimationFrame(tick);
}

function animateWheelToSector(sectorIndex, onDone) {
  state.isSpinning = true;
  const arc = (Math.PI * 2) / SECTORS.length;
  // 1-sektor (+50 ⭐️ yonida) yoki 5-sektor (+25 ⭐️ yonida) tushganda chegaraga juda yaqin to'xtaydi (near-miss!)
  let innerOffset = arc * 0.5;
  if (sectorIndex === 1) {
    innerOffset = arc * 0.12;
  } else if (sectorIndex === 5) {
    innerOffset = arc * 0.12;
  }
  const targetPoint = sectorIndex * arc + innerOffset;
  const targetOffset = (Math.PI * 2 - targetPoint) % (Math.PI * 2);
  const extraSpins = 7 * Math.PI * 2;
  const startRot = state.currentRotation;
  const normalizedCurrent = startRot % (Math.PI * 2);
  const delta = extraSpins + ((targetOffset - normalizedCurrent + Math.PI * 2) % (Math.PI * 2));
  const duration = 5600;
  const startTime = performance.now();
  let lastSectorSound = -1;

  // Sekin boshlanib, tezlashib, oxirgi 2 soniyada juda mayin sekinlashadigan egri chiziq
  function smoothCurve(t) {
    if (t < 0.15) {
      const p = t / 0.15;
      return 0.06 * (p * p);
    }
    const p = (t - 0.15) / 0.85;
    return 0.06 + 0.94 * (1 - Math.pow(1 - p, 4.2));
  }

  function step(now) {
    const elapsed = now - startTime;
    const t = Math.min(elapsed / duration, 1);
    const eased = smoothCurve(t);
    const current = startRot + delta * eased;
    state.currentRotation = current;
    drawWheel(current);

    const currentSec = Math.floor(((current % (Math.PI * 2)) / arc)) % SECTORS.length;
    if (currentSec !== lastSectorSound && t < 0.98) {
      lastSectorSound = currentSec;
      playTick();
      haptic("light");
    }

    if (t < 1) {
      requestAnimationFrame(step);
    } else {
      state.isSpinning = false;
      onDone();
    }
  }
  requestAnimationFrame(step);
}

function updateUI() {
  document.getElementById("coin-balance").textContent = state.coins >= 999999 ? "∞" : state.coins;
  document.getElementById("star-balance").textContent = state.stars;
  document.getElementById("wallet-stars").textContent = state.stars;

  const pct = Math.min(100, Math.round((state.stars / 10) * 100));
  document.getElementById("withdraw-progress").style.width = `${pct}%`;

  const withdrawBtn = document.getElementById("btn-withdraw");
  const hint = document.getElementById("withdraw-hint");
  if (state.stars >= 10) {
    withdrawBtn.disabled = false;
    hint.textContent = "✅ Balansingiz yetarli! Yechib olishingiz mumkin.";
  } else {
    withdrawBtn.disabled = true;
    hint.textContent = `Yana ${10 - state.stars} ⭐️ kerak`;
  }

  document.getElementById("ref-link-text").textContent = state.refLink;
  document.getElementById("friends-count-badge").textContent = `${state.friends.length} nafar`;

  const friendsEl = document.getElementById("friends-list");
  if (!state.friends.length) {
    friendsEl.innerHTML = `<li class="empty-state">Hali do‘stlar taklif qilinmagan.</li>`;
  } else {
    friendsEl.innerHTML = state.friends
      .map(
        (f) =>
          `<li><span>👤 ${f.full_name}</span><span class="gold-text">+1 ✨ LMS</span></li>`
      )
      .join("");
  }

  const historyEl = document.getElementById("history-list");
  if (!state.history.length) {
    historyEl.innerHTML = `<li class="empty-state">Hali amallar yo‘q.</li>`;
  } else {
    historyEl.innerHTML = state.history
      .map((h) => `<li><span>${h.title}</span><span>${h.amount}</span></li>`)
      .join("");
  }
}

function showResultBanner(wonStars, text) {
  const banner = document.getElementById("spin-result-banner");
  banner.textContent = text;
  banner.className = `result-banner glass-card ${wonStars > 0 ? "win" : "lose"}`;
}

async function loadState() {
  const user = tg?.initDataUnsafe?.user;
  if (user) {
    const fullName = [user.first_name, user.last_name].filter(Boolean).join(" ");
    document.getElementById("user-name").textContent = fullName || "Foydalanuvchi";
    document.getElementById("user-id-badge").textContent = `ID: ${user.id}`;
    if (user.photo_url) {
      document.getElementById("user-avatar").src = user.photo_url;
    }
  }

  try {
    const data = await api("/api/me");
    state.coins = data.coins;
    state.stars = data.stars;
    state.refLink = data.ref_link;
    state.friends = data.friends || [];
    state.history = data.history || [];

    document.getElementById("sub-link-1").href = data.channels[0].url;
    document.getElementById("sub-link-2").href = data.channels[1].url;
    document.getElementById("sub-link-1").textContent = `📢 ${data.channels[0].title}`;
    document.getElementById("sub-link-2").textContent = `📢 ${data.channels[1].title}`;

    const modal = document.getElementById("sub-modal");
    if (!data.subscribed) {
      modal.classList.remove("hidden");
    } else {
      modal.classList.add("hidden");
    }
    updateUI();
  } catch (err) {
    console.error(err);
  }
}

async function handleCoinSpin() {
  if (state.isSpinning) return;
  haptic("medium");
  try {
    const res = await api("/api/spin/coin", "POST");
    state.coins = res.coins;
    updateUI();
    animateWheelToSector(res.sector_index, () => {
      state.coins = res.coins;
      state.stars = res.stars;
      state.history = res.history || state.history;
      updateUI();
      if (res.won_stars > 0) {
        haptic("success");
        launchConfetti();
        showResultBanner(res.won_stars, `🎉 Tabriklaymiz! +${res.won_stars} ⭐️ Stars yutdingiz!`);
      } else if (res.won_coins > 0) {
        haptic("success");
        showResultBanner(1, `✨ +${res.won_coins} Lumis (LMS) qaytib tushdi! Yana aylantiring!`);
      } else {
        haptic("warning");
        showResultBanner(0, "😔 Omadingiz kelmadi. Yana urinib ko‘ring!");
      }
    });
  } catch (err) {
    haptic("error");
    tg?.showAlert ? tg.showAlert(err.message) : alert(err.message);
  }
}

async function handleStarsSpin() {
  if (state.isSpinning) return;
  haptic("medium");
  try {
    const { invoice_url, payment_id } = await api("/api/spin/stars-invoice", "POST");
    if (!tg?.openInvoice) {
      throw new Error("Telegram WebApp ichida oching.");
    }
    tg.openInvoice(invoice_url, async (status) => {
      if (status === "paid") {
        const res = await api("/api/spin/stars-execute", "POST", { payment_id });
        animateWheelToSector(res.sector_index, () => {
          state.stars = res.stars;
          state.history = res.history || state.history;
          updateUI();
          if (res.won_stars > 0) {
            haptic("success");
            launchConfetti();
            showResultBanner(res.won_stars, `🎉 Tabriklaymiz! +${res.won_stars} ⭐️ Stars yutdingiz!`);
          } else {
            haptic("warning");
            showResultBanner(0, "😔 Omadingiz kelmadi. Yana urinib ko‘ring!");
          }
        });
      }
    });
  } catch (err) {
    haptic("error");
    tg?.showAlert ? tg.showAlert(err.message) : alert(err.message);
  }
}

async function handleWithdraw() {
  haptic("medium");
  try {
    const res = await api("/api/withdraw", "POST");
    state.stars = res.stars;
    state.history = res.history || state.history;
    updateUI();
    haptic("success");
    tg?.showAlert
      ? tg.showAlert("✅ 10 Stars yechib olish arizangiz Adminga yuborildi!")
      : alert("Ariza yuborildi!");
  } catch (err) {
    haptic("error");
    tg?.showAlert ? tg.showAlert(err.message) : alert(err.message);
  }
}

function renderMarket() {
  const grid = document.getElementById("market-grid");
  if (!grid) return;
  grid.innerHTML = MARKET_ITEMS.map(
    (item) => `
      <div class="market-item">
        <div class="market-emoji">${item.emoji}</div>
        <div class="market-name">${item.name}</div>
        <div class="market-price">${item.priceLabel}</div>
        <button class="market-buy-btn" data-item-id="${item.id}" type="button">
          Sotib olish
        </button>
      </div>
    `
  ).join("");

  grid.querySelectorAll(".market-buy-btn").forEach((btn) => {
    btn.addEventListener("click", () => handleBuyMarket(btn.dataset.itemId));
  });
}

async function handleBuyMarket(itemId) {
  haptic("medium");
  try {
    const res = await api("/api/market/buy", "POST", { item_id: itemId });
    state.coins = res.coins;
    state.stars = res.stars;
    state.history = res.history || state.history;
    updateUI();
    haptic("success");
    launchConfetti();
    tg?.showAlert ? tg.showAlert(res.message) : alert(res.message);
  } catch (err) {
    haptic("error");
    tg?.showAlert ? tg.showAlert(err.message) : alert(err.message);
  }
}

// Navigation
document.querySelectorAll(".nav-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    haptic("light");
    document.querySelectorAll(".nav-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(btn.dataset.tab).classList.add("active");
  });
});

document.getElementById("btn-spin-coin").addEventListener("click", handleCoinSpin);
document.getElementById("btn-spin-stars").addEventListener("click", handleStarsSpin);
document.getElementById("btn-withdraw").addEventListener("click", handleWithdraw);

document.getElementById("btn-check-sub").addEventListener("click", async () => {
  haptic("medium");
  await loadState();
  const modal = document.getElementById("sub-modal");
  if (!modal.classList.contains("hidden")) {
    haptic("error");
    tg?.showAlert
      ? tg.showAlert("❌ Hali barcha kanallarga obuna bo‘lmagansiz!")
      : alert("Obuna bo'lmagansiz!");
  } else {
    haptic("success");
  }
});

document.getElementById("btn-share-ref").addEventListener("click", () => {
  haptic("light");
  const text = encodeURIComponent("🎡 Omad Charxpalagini aylantirib Telegram Stars yutib oling!");
  const url = `https://t.me/share/url?url=${encodeURIComponent(state.refLink)}&text=${text}`;
  tg?.openTelegramLink ? tg.openTelegramLink(url) : window.open(url, "_blank");
});

document.getElementById("btn-copy-ref").addEventListener("click", async () => {
  haptic("light");
  await navigator.clipboard.writeText(state.refLink);
  tg?.showAlert ? tg.showAlert("📋 Referal havola nusxalandi!") : alert("Nusxalandi!");
});

initBulbs();
renderMarket();
drawWheel(0);
loadState();
