"use strict";

const form = document.getElementById("staff-login");
const submit = document.getElementById("staff-submit");
const message = document.getElementById("login-error");

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (submit.disabled) return;
  submit.disabled = true;
  message.hidden = true;
  try {
    const session = await fetch("/api/session", { credentials: "same-origin", cache: "no-store" });
    if (!session.ok) throw new Error("请刷新页面并重新登录。");
    const { csrf_token } = await session.json();
    const response = await fetch("/api/staff/login", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf_token },
      body: JSON.stringify({ username: form.elements.username.value.trim(), password: form.elements.password.value })
    });
    if (!response.ok) {
      const result = await response.json();
      throw new Error(result.error || "登录失败，请重试。");
    }
    form.reset();
    location.replace("/staff");
  } catch (error) {
    message.textContent = error instanceof TypeError ? "暂时无法连接 BookBridge，请检查网络后重试。" : error.message;
    message.hidden = false;
    submit.disabled = false;
  }
});
