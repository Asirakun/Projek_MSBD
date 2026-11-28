"use strict";

const form = document.getElementById("loginForm");
const username = document.getElementById("username");
const password = document.getElementById("password");
const toggle = document.getElementById("togglePassword");
const submit = document.getElementById("loginButton");
const message = document.getElementById("loginMessage");
const submitLabel = submit.firstElementChild;

toggle.addEventListener("click", () => {
  const show = password.type === "password";
  password.type = show ? "text" : "password";
  toggle.setAttribute("aria-pressed", String(show));
  toggle.textContent = show ? "Sembunyikan" : "Tampilkan";
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (submit.disabled) return;
  message.hidden = true;
  submit.disabled = true;
  submitLabel.textContent = "Sedang masuk…";
  let signedIn = false;
  try {
    const response = await fetch(form.action, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: username.value, password: password.value }),
      redirect: "error",
    });
    if (response.status === 204) {
      signedIn = true;
      location.replace("/");
      return;
    }
    if (response.status === 401) {
      password.value = "";
      password.focus();
    }
    const errors = {
      401: "Nama pengguna atau kata sandi salah.",
      422: "Periksa nama pengguna dan kata sandi.",
      429: "Terlalu banyak percobaan. Coba lagi dalam satu menit.",
    };
    message.textContent = errors[response.status] || "Layanan login sementara tidak tersedia. Coba lagi.";
  } catch {
    message.textContent = "Koneksi terputus. Periksa jaringan dan coba lagi.";
  } finally {
    if (!signedIn) {
      message.hidden = false;
      submit.disabled = false;
      submitLabel.textContent = "Masuk";
    }
  }
});
submit.disabled = false;

const canvas = document.getElementById("marketArt");
const context = canvas.getContext("2d");
if (context) {
  const traces = [
    { color: "#b5ef65", points: [.79, .78, .68, .74, .49, .57, .53, .31, .41, .21, .33, .14, .19, .06] },
    { color: "#82a1ff", points: [.88, .87, .79, .83, .64, .69, .63, .47, .54, .36, .46, .29, .31, .17] },
  ];
  new ResizeObserver(() => {
    const { width, height } = canvas.getBoundingClientRect();
    if (!width || !height) return;
    const scale = devicePixelRatio;
    canvas.width = width * scale;
    canvas.height = height * scale;
    context.scale(scale, scale);
    context.strokeStyle = "#ffffff12";
    for (let y = 0; y < height; y += 35) {
      context.beginPath();
      context.moveTo(0, y);
      context.lineTo(width, y);
      context.stroke();
    }
    for (const { color, points } of traces) {
      context.beginPath();
      points.forEach((point, index) => {
        context.lineTo(width * index / (points.length - 1), 15 + point * (height - 35));
      });
      context.strokeStyle = color;
      context.globalAlpha = .55;
      context.lineWidth = 1.7;
      context.stroke();
    }
  }).observe(canvas);
}
