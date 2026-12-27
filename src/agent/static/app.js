"use strict";

const chatEl = document.getElementById("chat");
const formEl = document.getElementById("chat-form");
const inputEl = document.getElementById("msg-input");
const sendBtn = document.getElementById("send-btn");
const resetBtn = document.getElementById("reset-btn");
const userBadge = document.getElementById("user-badge");
const modelInfo = document.getElementById("model-info");

const langItBtn = document.getElementById("lang-it-btn");
const langEnBtn = document.getElementById("lang-en-btn");

const loginOpenBtn = document.getElementById("login-open-btn");
const registerOpenBtn = document.getElementById("register-open-btn");
const bookingsOpenBtn = document.getElementById("bookings-open-btn");
const deleteAccountOpenBtn = document.getElementById("delete-account-open-btn");
const logoutBtn = document.getElementById("logout-btn");

const authModal = document.getElementById("auth-modal");
const authModalTitle = document.getElementById("auth-modal-title");
const authCloseBtn = document.getElementById("auth-close-btn");
const authForm = document.getElementById("auth-form");
const authError = document.getElementById("auth-error");
const authSubmitBtn = document.getElementById("auth-submit-btn");
const authSwitchText = document.getElementById("auth-switch-text");
const authSwitchBtn = document.getElementById("auth-switch-btn");

const registerFields = document.getElementById("register-fields");
const registerPhoneField = document.getElementById("register-phone-field");
const firstNameInput = document.getElementById("auth-first-name");
const lastNameInput = document.getElementById("auth-last-name");
const emailInput = document.getElementById("auth-email");
const passwordInput = document.getElementById("auth-password");
const phoneInput = document.getElementById("auth-phone");

const bookingsModal = document.getElementById("bookings-modal");
const bookingsModalTitle = document.getElementById("bookings-modal-title");
const bookingsCloseBtn = document.getElementById("bookings-close-btn");
const bookingsDoneBtn = document.getElementById("bookings-done-btn");
const bookingsRefreshBtn = document.getElementById("bookings-refresh-btn");
const bookingsError = document.getElementById("bookings-error");
const bookingsList = document.getElementById("bookings-list");

const deleteModal = document.getElementById("delete-account-modal");
const deleteModalTitle = document.getElementById("delete-modal-title");
const deleteCloseBtn = document.getElementById("delete-close-btn");
const deleteCancelBtn = document.getElementById("delete-cancel-btn");
const deleteConfirmBtn = document.getElementById("delete-confirm-btn");
const deleteError = document.getElementById("delete-error");
const deleteDesc = document.getElementById("delete-modal-desc");
const deleteSteps = document.getElementById("delete-modal-steps");

const localeCache = {};
let uiStrings = {};
let currentLang = localStorage.getItem("openconcierge_lang") === "en" ? "en" : "it";
let sessionId = localStorage.getItem("openconcierge_session_id") || "";
let currentUser = null;
let currentModelName = null;
let authMode = "login";
let hasUserInteracted = false;

function tr(key, vars = {}) {
    const raw = uiStrings[key];
    if (typeof raw !== "string") return raw ?? key;
    return raw.replace(/\{(\w+)\}/g, (_, k) => (vars[k] !== undefined ? String(vars[k]) : `{${k}}`));
}

function escapeHtml(value) {
    return String(value ?? "")
    .replace(/&/g, "\x26amp;")
    .replace(/</g, "\x26lt;")
    .replace(/>/g, "\x26gt;")
    .replace(/"/g, "\x26quot;");
}

function formatIsoDate(isoStr) {
    if (!isoStr || !/^\d{4}-\d{2}-\d{2}$/.test(isoStr)) return isoStr || "";
    const [y, m, d] = isoStr.split("-");
    return currentLang === "en" ? `${m}/${d}/${y}` : `${d}/${m}/${y}`;
}

async function loadLocale(lang) {
    if (localeCache[lang]) {
        uiStrings = localeCache[lang];
        return;
    }
    const res = await fetch(`/api/locales/${encodeURIComponent(lang)}`);
    if (!res.ok) return;
    const data = await res.json();
    localeCache[lang] = data.ui || {};
    uiStrings = localeCache[lang];
}

function applyTranslations() {
    document.documentElement.lang = currentLang;
    langItBtn.classList.toggle("active", currentLang === "it");
    langEnBtn.classList.toggle("active", currentLang === "en");

    modelInfo.textContent = currentModelName
    ? `${tr("model_label")}: ${currentModelName}`
    : tr("loading");

    loginOpenBtn.textContent = tr("login");
    registerOpenBtn.textContent = tr("register");
    bookingsOpenBtn.textContent = tr("my_bookings");
    deleteAccountOpenBtn.textContent = tr("delete_account");
    logoutBtn.textContent = tr("logout");
    resetBtn.textContent = tr("new_chat");
    inputEl.placeholder = tr("input_placeholder");
    sendBtn.textContent = tr("send");

    document.getElementById("label-first-name").textContent = tr("first_name");
    document.getElementById("label-last-name").textContent = tr("last_name");
    document.getElementById("label-email").textContent = tr("email");
    document.getElementById("label-password").textContent = tr("password");
    document.getElementById("label-phone").textContent = tr("phone_optional");

    bookingsModalTitle.textContent = tr("my_bookings");
    bookingsRefreshBtn.textContent = tr("refresh");
    bookingsDoneBtn.textContent = tr("close");

    deleteModalTitle.textContent = tr("delete_account");
    deleteDesc.textContent = tr("delete_desc");
    const steps = Array.isArray(uiStrings.delete_steps) ? uiStrings.delete_steps : [];
    deleteSteps.innerHTML = steps.map((step) => `<li>${escapeHtml(step)}</li>`).join("");
    deleteCancelBtn.textContent = tr("cancel");
    deleteConfirmBtn.textContent = tr("delete_confirm_btn");

    updateAuthUI(currentUser);
    if (!authModal.classList.contains("hidden")) {
        updateAuthModalLabels();
    }
    if (!hasUserInteracted) {
        showWelcome();
    }
}

async function setLanguage(lang) {
    currentLang = lang === "en" ? "en" : "it";
    localStorage.setItem("openconcierge_lang", currentLang);
    await loadLocale(currentLang);
    applyTranslations();
}

function updateAuthUI(user) {
    currentUser = user && user.user_id ? user : null;
    if (currentUser) {
        userBadge.textContent = `${currentUser.first_name} ${currentUser.last_name} (#${currentUser.user_id})`;
        userBadge.classList.add("authenticated");
        loginOpenBtn.classList.add("hidden");
        registerOpenBtn.classList.add("hidden");
        bookingsOpenBtn.classList.remove("hidden");
        deleteAccountOpenBtn.classList.remove("hidden");
        logoutBtn.classList.remove("hidden");
    } else {
        userBadge.textContent = tr("guest_badge");
        userBadge.classList.remove("authenticated");
        loginOpenBtn.classList.remove("hidden");
        registerOpenBtn.classList.remove("hidden");
        bookingsOpenBtn.classList.add("hidden");
        deleteAccountOpenBtn.classList.add("hidden");
        logoutBtn.classList.add("hidden");
    }
}

function updateAuthModalLabels() {
    const isRegister = authMode === "register";
    authModalTitle.textContent = isRegister ? tr("create_account") : tr("login");
    authSubmitBtn.textContent = isRegister ? tr("register") : tr("login");
    authSwitchText.textContent = isRegister ? tr("already_have_account") : tr("no_account_yet");
    authSwitchBtn.textContent = isRegister ? tr("login") : tr("register");
}

function openAuthModal(mode) {
    authMode = mode;
    const isRegister = mode === "register";
    updateAuthModalLabels();

    registerFields.classList.toggle("hidden", !isRegister);
    registerPhoneField.classList.toggle("hidden", !isRegister);
    firstNameInput.required = isRegister;
    lastNameInput.required = isRegister;
    passwordInput.autocomplete = isRegister ? "new-password" : "current-password";

    authError.classList.add("hidden");
    authError.textContent = "";
    passwordInput.value = "";

    authModal.classList.remove("hidden");
    (isRegister ? firstNameInput : emailInput).focus();
}

function closeAuthModal() {
    authModal.classList.add("hidden");
    authError.classList.add("hidden");
    passwordInput.value = "";
}

function showAuthError(msg) {
    authError.textContent = msg;
    authError.classList.remove("hidden");
}

function normalizeSpaces(str) {
    return String(str ?? "").replace(/[\u00a0\u202f]/g, " ");
}

function renderInlineMarkdown(escaped) {
    return escaped
    .replace(/`([^`\n]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, "$1<em>$2</em>");
}

function splitTableRow(line) {
    return line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
}

function isTableSeparator(line) {
    const cells = splitTableRow(line);
    return cells.length >= 2 && cells.every((c) => /^:?-{3,}:?$/.test(c));
}

function hasFollowingOrderedItem(lines, startIdx) {
    let j = startIdx;
    while (j < lines.length && (/^\s*[-*]\s+/.test(lines[j]) || !lines[j].trim())) {
        j++;
    }
    return j < lines.length && /^\s*\d+\.\s+/.test(lines[j]);
}

function renderMarkdown(rawText) {
    const text = normalizeSpaces(rawText).replace(/\r\n?/g, "\n");
    const codeBlocks = [];
    const withPlaceholders = text.replace(/```([a-zA-Z0-9_-]*)\n([\s\S]*?)```/g, (_, lang, code) => {
        const idx = codeBlocks.length;
        const cls = lang ? ` class="lang-${escapeHtml(lang)}"` : "";
        codeBlocks.push(`<pre><code${cls}>${escapeHtml(code.replace(/\n$/, ""))}</code></pre>`);
        return `\n@@CODEBLOCK_${idx}@@\n`;
    });

    const lines = withPlaceholders.split("\n");
    const html = [];
    let i = 0;

    while (i < lines.length) {
        const line = lines[i];
        const trimmed = line.trim();

        if (!trimmed) {
            i++;
            continue;
        }

        // GFM table
        if (trimmed.includes("|") && i + 1 < lines.length && isTableSeparator(lines[i + 1])) {
            const headers = splitTableRow(line);
            const aligns = splitTableRow(lines[i + 1]).map((cell) => {
                const left = cell.startsWith(":");
                const right = cell.endsWith(":");
                if (left && right) return "center";
                if (right) return "right";
                if (left) return "left";
                return "";
            });

            const thead = "<thead><tr>" + headers.map((h, idx) => {
                const al = aligns[idx] ? ` style="text-align:${aligns[idx]}"` : "";
                return `<th${al}>${renderInlineMarkdown(escapeHtml(h))}</th>`;
            }).join("") + "</tr></thead>";

            i += 2;
            const rows = [];
            while (i < lines.length && lines[i].trim().includes("|") && lines[i].trim() !== "") {
                const cells = splitTableRow(lines[i]);
                rows.push(
                    "<tr>" + headers.map((_, idx) => {
                        const al = aligns[idx] ? ` style="text-align:${aligns[idx]}"` : "";
                        return `<td${al}>${renderInlineMarkdown(escapeHtml(cells[idx] ?? ""))}</td>`;
                    }).join("") + "</tr>"
                );
                i++;
            }
            html.push(`<div class="table-wrap"><table>${thead}<tbody>${rows.join("")}</tbody></table></div>`);
            continue;
        }

        // Fenced code block
        const cbMatch = trimmed.match(/^@@CODEBLOCK_(\d+)@@$/);
        if (cbMatch && codeBlocks[Number(cbMatch[1])] !== undefined) {
            html.push(codeBlocks[Number(cbMatch[1])]);
            i++;
            continue;
        }

        // Headings
        const hMatch = trimmed.match(/^(#{1,3})\s+(.*)$/);
        if (hMatch) {
            const level = hMatch[1].length;
            html.push(`<h${level}>${renderInlineMarkdown(escapeHtml(hMatch[2]))}</h${level}>`);
            i++;
            continue;
        }

        // Unordered list
        if (/^[-*]\s+/.test(trimmed)) {
            const items = [];
            while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
                const itemText = lines[i].replace(/^\s*[-*]\s+/, "");
                items.push(`<li>${renderInlineMarkdown(escapeHtml(itemText))}</li>`);
                i++;
            }
            html.push(`<ul>${items.join("")}</ul>`);
            continue;
        }

        // Ordered list (with nested unordered sub-items)
        if (/^\d+\.\s+/.test(trimmed)) {
            const firstMatch = trimmed.match(/^(\d+)\.\s+/);
            const startNum = firstMatch ? Number(firstMatch[1]) : 1;
            const items = [];
            let usedUnindentedSubBullets = false;

            while (i < lines.length) {
                const curMatch = lines[i].match(/^\s*\d+\.\s+(.*)$/);
                if (!curMatch) break;

                let itemHtml = renderInlineMarkdown(escapeHtml(curMatch[1]));
                i++;

                const subItems = [];
                while (i < lines.length) {
                    const nextTrimmed = lines[i].trim();
                    if (!nextTrimmed) {
                        const peek = lines[i + 1];
                        if (peek && (/^\s+[-*]\s+/.test(peek) || /^\s*\d+\.\s+/.test(peek))) {
                            i++;
                            continue;
                        }
                        break;
                    }
                    const isIndentedBullet = /^\s+[-*]\s+/.test(lines[i]);
                    const isBullet = /^\s*[-*]\s+/.test(lines[i]);
                    if (isIndentedBullet) {
                        subItems.push(
                            `<li>${renderInlineMarkdown(escapeHtml(lines[i].replace(/^\s*[-*]\s+/, "")))}</li>`
                        );
                        i++;
                        continue;
                    }
                    if (isBullet && (usedUnindentedSubBullets || hasFollowingOrderedItem(lines, i))) {
                        usedUnindentedSubBullets = true;
                        subItems.push(
                            `<li>${renderInlineMarkdown(escapeHtml(lines[i].replace(/^\s*[-*]\s+/, "")))}</li>`
                        );
                        i++;
                        continue;
                    }
                    break;
                }

                if (subItems.length > 0) {
                    itemHtml += `<ul>${subItems.join("")}</ul>`;
                }
                items.push(`<li>${itemHtml}</li>`);
            }

            const startAttr = startNum > 1 ? ` start="${startNum}"` : "";
            html.push(`<ol${startAttr}>${items.join("")}</ol>`);
            continue;
        }

        // Paragraph
        const paraLines = [];
        while (
            i < lines.length &&
            lines[i].trim() &&
            !/^@@CODEBLOCK_\d+@@$/.test(lines[i].trim()) &&
            !/^(#{1,3})\s+/.test(lines[i].trim()) &&
            !/^\s*[-*]\s+/.test(lines[i]) &&
            !/^\s*\d+\.\s+/.test(lines[i]) &&
            !(lines[i].trim().includes("|") && i + 1 < lines.length && isTableSeparator(lines[i + 1]))
        ) {
            paraLines.push(renderInlineMarkdown(escapeHtml(lines[i])));
            i++;
        }
        html.push(`<p>${paraLines.join("<br>")}</p>`);
    }

    return html.join("");
}

function appendMessage(role, text, meta = null) {
    const div = document.createElement("div");
    div.className = `msg ${role}`;

    const body = document.createElement("div");
    body.className = "msg-body";
    if (role === "user") {
        body.textContent = text;
    } else {
        body.innerHTML = renderMarkdown(text);
    }
    div.appendChild(body);

    if (meta && (meta.tool_calls?.length || meta.usage)) {
        const trace = document.createElement("div");
        trace.className = "trace";
        const parts = [];
        if (meta.tool_calls && meta.tool_calls.length > 0) {
            const badges = meta.tool_calls
            .map((tc) => `<code>${escapeHtml(tc.name)} (${escapeHtml(tc.status)})</code>`)
            .join("");
            parts.push(`Tools: ${badges}`);
        }
        if (meta.usage) {
            parts.push(`Tokens: ${meta.usage.input_tokens} in / ${meta.usage.output_tokens} out`);
        }
        trace.innerHTML = parts.join(" · ");
        div.appendChild(trace);
    }

    chatEl.appendChild(div);
    chatEl.scrollTop = chatEl.scrollHeight;
    return div;
}

function appendPendingActionWidget(pendingAction) {
    if (!pendingAction || !pendingAction.action_id) return;

    const card = document.createElement("div");
    card.className = "msg bot hitl-card";
    const s = pendingAction.summary || {};

    if (pendingAction.requires_payment_guarantee) {
        const roomLabel = s.category_name
        ? `${s.category_name}${s.room_number ? ` (n. ${s.room_number})` : ""}`
        : `#${s.room_id}`;
        const datesDisplay = `${formatIsoDate(s.check_in_date)} – ${formatIsoDate(s.check_out_date)}`;
        const rateHtml =
        s.base_rate != null ? `€${Number(s.base_rate).toFixed(2)}${tr("per_night")}` : "—";
        const totalHtml =
        s.total_amount != null ? `€${Number(s.total_amount).toFixed(2)}` : "—";
        const pct = s.guarantee_percent || 30;
        const preauthText =
        s.preauth_amount != null
        ? tr("checkout_preauth_amount", { pct, amt: Number(s.preauth_amount).toFixed(2) })
        : tr("checkout_preauth_pct", { pct });

        card.innerHTML = `
        <div class="checkout-header">
        <strong>${escapeHtml(s.hotel_name || "Grand Hotel Partenope")}</strong>
        <span class="guarantee-badge">${escapeHtml(tr("checkout_badge"))}</span>
        </div>
        <div class="summary-grid">
        <div><span class="summary-label">${escapeHtml(tr("room_label"))}</span><strong>${escapeHtml(roomLabel)}</strong></div>
        <div><span class="summary-label">${escapeHtml(tr("dates_label"))}</span><strong>${escapeHtml(datesDisplay)}</strong></div>
        <div><span class="summary-label">${escapeHtml(tr("nights_label"))}</span><strong>${escapeHtml(s.nights ?? "—")}</strong></div>
        <div><span class="summary-label">${escapeHtml(tr("rate_label"))}</span><strong>${escapeHtml(rateHtml)}</strong></div>
        <div><span class="summary-label">${escapeHtml(tr("total_label"))}</span><strong>${escapeHtml(totalHtml)}</strong></div>
        </div>
        <div class="preauth-pill">${escapeHtml(preauthText)}</div>
        <p class="guarantee-explain">${escapeHtml(tr("checkout_explain"))}</p>
        <form class="checkout-form">
        <div class="checkout-form-head">
        <span class="summary-label">${escapeHtml(tr("card_number_label"))}</span>
        <button type="button" class="link-btn fill-demo-btn">${escapeHtml(tr("fill_demo_card"))}</button>
        </div>
        <div class="form-error hidden checkout-error"></div>
        <div class="field">
        <label>${escapeHtml(tr("cardholder_label"))}</label>
        <input name="cardholder" type="text" autocomplete="cc-name" required />
        </div>
        <div class="field">
        <label>${escapeHtml(tr("card_number_label"))}</label>
        <input name="card_number" type="text" inputmode="numeric" placeholder="4242 4242 4242 4242" maxlength="19" required />
        </div>
        <div class="field-row">
        <div class="field">
        <label>${escapeHtml(tr("expiry_label"))}</label>
        <input name="expiry" type="text" placeholder="12/28" maxlength="5" required />
        </div>
        <div class="field">
        <label>${escapeHtml(tr("cvv_label"))}</label>
        <input name="cvv" type="password" inputmode="numeric" placeholder="123" maxlength="4" required />
        </div>
        </div>
        <div class="hitl-actions">
        <button type="button" class="secondary hitl-cancel-btn">${escapeHtml(tr("cancel"))}</button>
        <button type="submit" class="primary hitl-confirm-btn">${escapeHtml(tr("confirm_booking_btn"))}</button>
        </div>
        <div class="demo-notice">${escapeHtml(tr("demo_notice"))}</div>
        </form>
        `;

        const checkoutForm = card.querySelector(".checkout-form");
        const fillBtn = card.querySelector(".fill-demo-btn");
        const cancelBtn = card.querySelector(".hitl-cancel-btn");
        const confirmBtn = card.querySelector(".hitl-confirm-btn");
        const errorBox = card.querySelector(".checkout-error");

        fillBtn.addEventListener("click", () => {
            const defaultHolder = currentUser
            ? `${currentUser.first_name} ${currentUser.last_name}`
            : "Mario Rossi";
            checkoutForm.cardholder.value = defaultHolder;
            checkoutForm.card_number.value = "4242 4242 4242 4242";
            checkoutForm.expiry.value = "12/28";
            checkoutForm.cvv.value = "123";
            errorBox.classList.add("hidden");
        });

        checkoutForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            errorBox.classList.add("hidden");
            await submitPendingDecision(
                pendingAction.action_id,
                "confirm",
                {
                    cardholder: checkoutForm.cardholder.value.trim(),
                                        card_number: checkoutForm.card_number.value.trim(),
                                        expiry: checkoutForm.expiry.value.trim(),
                                        cvv: checkoutForm.cvv.value.trim(),
                },
                card,
                confirmBtn,
                cancelBtn,
                errorBox
            );
        });

        cancelBtn.addEventListener("click", async () => {
            errorBox.classList.add("hidden");
            await submitPendingDecision(
                pendingAction.action_id,
                "cancel",
                null,
                card,
                confirmBtn,
                cancelBtn,
                errorBox
            );
        });
    } else {
        let title = tr("confirm");
        let detailsHtml = "";

        if (pendingAction.tool_name === "add_extra_service") {
            title = tr("hitl_title_add_extra");
            const svcLabel = s.service_name || `#${s.service_id}`;
            const costHtml = s.added_cost != null ? `€${Number(s.added_cost).toFixed(2)}` : "—";
            detailsHtml = `
            <div><span class="summary-label">${escapeHtml(tr("booking_id"))}</span><strong>#${escapeHtml(s.booking_id)}</strong></div>
            <div><span class="summary-label">${escapeHtml(tr("hitl_service"))}</span><strong>${escapeHtml(svcLabel)}</strong></div>
            <div><span class="summary-label">${escapeHtml(tr("hitl_qty"))}</span><strong>${escapeHtml(s.quantity)}</strong></div>
            <div><span class="summary-label">${escapeHtml(tr("hitl_added_cost"))}</span><strong>${escapeHtml(costHtml)}</strong></div>
            `;
        } else if (pendingAction.tool_name === "cancel_booking") {
            title = tr("hitl_title_cancel");
            const roomInfo = s.category_name
            ? `${s.category_name}${s.room_number ? ` (n. ${s.room_number})` : ""}`
            : "";
            detailsHtml = `
            <div><span class="summary-label">${escapeHtml(tr("booking_id"))}</span><strong>#${escapeHtml(s.booking_id)}</strong></div>
            ${roomInfo ? `<div><span class="summary-label">${escapeHtml(tr("room_label"))}</span><strong>${escapeHtml(roomInfo)}</strong></div>` : ""}
            ${s.check_in_display ? `<div><span class="summary-label">${escapeHtml(tr("dates_label"))}</span><strong>${escapeHtml(s.check_in_display)} – ${escapeHtml(s.check_out_display)}</strong></div>` : ""}
            `;
        } else if (pendingAction.tool_name === "delete_account") {
            title = tr("hitl_title_delete");
            detailsHtml = `
            <div><span class="summary-label">${escapeHtml(tr("hitl_account"))}</span><strong>${escapeHtml(s.full_name || "")} (${escapeHtml(s.email || "")})</strong></div>
            `;
        }

        card.innerHTML = `
        <div class="checkout-header">
        <strong>${escapeHtml(title)}</strong>
        </div>
        <div class="summary-grid">${detailsHtml}</div>
        <div class="form-error hidden checkout-error"></div>
        <div class="hitl-actions">
        <button type="button" class="secondary hitl-cancel-btn">${escapeHtml(tr("cancel"))}</button>
        <button type="button" class="${pendingAction.tool_name === "delete_account" ? "danger" : "primary"} hitl-confirm-btn">${escapeHtml(tr("confirm"))}</button>
        </div>
        `;

        const cancelBtn = card.querySelector(".hitl-cancel-btn");
        const confirmBtn = card.querySelector(".hitl-confirm-btn");
        const errorBox = card.querySelector(".checkout-error");

        confirmBtn.addEventListener("click", async () => {
            errorBox.classList.add("hidden");
            await submitPendingDecision(
                pendingAction.action_id,
                "confirm",
                null,
                card,
                confirmBtn,
                cancelBtn,
                errorBox
            );
        });
        cancelBtn.addEventListener("click", async () => {
            errorBox.classList.add("hidden");
            await submitPendingDecision(
                pendingAction.action_id,
                "cancel",
                null,
                card,
                confirmBtn,
                cancelBtn,
                errorBox
            );
        });
    }

    chatEl.appendChild(card);
    chatEl.scrollTop = chatEl.scrollHeight;
}

async function submitPendingDecision(
    actionId,
    decision,
    paymentGuarantee,
    cardEl,
    confirmBtn,
    cancelBtn,
    errorBox
) {
    confirmBtn.disabled = true;
    cancelBtn.disabled = true;
    const origLabel = confirmBtn.textContent;
    if (decision === "confirm") {
        confirmBtn.textContent = tr("processing");
    }

    try {
        const res = await fetch("/api/confirm", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                session_id: sessionId,
                action_id: actionId,
                decision,
                payment_guarantee: paymentGuarantee,
                lang: currentLang,
            }),
        });
        const data = await res.json();

        if (res.status === 400 && data.status === "validation_error") {
            errorBox.textContent = data.error || tr("operation_failed");
            errorBox.classList.remove("hidden");
            confirmBtn.disabled = false;
            cancelBtn.disabled = false;
            return;
        }

        cardEl.querySelectorAll("input, button").forEach((el) => {
            el.disabled = true;
        });
        cardEl.classList.add("resolved");
        const badge = document.createElement("div");
        badge.className = `resolved-pill ${decision === "confirm" ? "ok" : "cancelled"}`;
        badge.textContent =
        decision === "confirm" ? tr("hitl_resolved_confirmed") : tr("hitl_resolved_cancelled");
        cardEl.appendChild(badge);

        if (!res.ok && !data.reply) {
            appendMessage("bot", data.error || tr("operation_failed"));
            return;
        }

        updateAuthUI(data.user);
        appendMessage("bot", data.reply || data.error || tr("operation_failed"), {
            tool_calls: data.tool_calls,
        });
    } catch (err) {
        errorBox.textContent = tr("connection_error", { msg: err.message });
        errorBox.classList.remove("hidden");
        confirmBtn.disabled = false;
        cancelBtn.disabled = false;
    } finally {
        confirmBtn.textContent = origLabel;
    }
}

function appendThinkingIndicator() {
    const div = document.createElement("div");
    div.className = "msg bot thinking";

    const spinner = document.createElement("span");
    spinner.className = "spinner";
    spinner.setAttribute("aria-hidden", "true");

    const label = document.createElement("span");
    label.textContent = tr("thinking");

    const timer = document.createElement("span");
    timer.className = "timer";
    timer.textContent = "0s";

    div.appendChild(spinner);
    div.appendChild(label);
    div.appendChild(timer);

    chatEl.appendChild(div);
    chatEl.scrollTop = chatEl.scrollHeight;

    const start = Date.now();
    const intervalId = setInterval(() => {
        const seconds = Math.floor((Date.now() - start) / 1000);
        timer.textContent = `${seconds}s`;
    }, 1000);

    return {
        element: div,
        stop() {
            clearInterval(intervalId);
        },
    };
}

async function loadHealth() {
    try {
        const res = await fetch("/health");
        const data = await res.json();
        currentModelName = data.model;
        modelInfo.textContent = `${tr("model_label")}: ${currentModelName}`;
    } catch {
        currentModelName = null;
        modelInfo.textContent = tr("server_unreachable");
    }
}

async function syncSession() {
    try {
        const qs = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : "";
        const res = await fetch(`/api/session${qs}`);
        if (!res.ok) return;
        const data = await res.json();
        sessionId = data.session_id;
        localStorage.setItem("openconcierge_session_id", sessionId);
        updateAuthUI(data.user);
        if (data.pending_action) {
            hasUserInteracted = true;
            appendPendingActionWidget(data.pending_action);
        } else if (!hasUserInteracted) {
            showWelcome();
        }
    } catch {
        updateAuthUI(null);
    }
}

function showWelcome() {
    hasUserInteracted = false;
    chatEl.innerHTML = "";
    if (currentUser) {
        const name = `${currentUser.first_name} ${currentUser.last_name}`.trim();
        appendMessage("bot", tr("welcome_authenticated", { name }));
    } else {
        appendMessage("bot", tr("welcome"));
    }
}

async function loadBookings() {
    bookingsError.classList.add("hidden");
    bookingsList.innerHTML = `<p class="muted-text">${escapeHtml(tr("bookings_loading"))}</p>`;

    try {
        const qs = `session_id=${encodeURIComponent(sessionId)}&lang=${encodeURIComponent(currentLang)}`;
        const res = await fetch(`/api/bookings?${qs}`);
        const data = await res.json();
        if (!res.ok) {
            bookingsError.textContent = data.error || tr("operation_failed");
            bookingsError.classList.remove("hidden");
            bookingsList.innerHTML = "";
            return;
        }

        const bookings = data.bookings || [];
        if (bookings.length === 0) {
            bookingsList.innerHTML = `<p class="muted-text">${escapeHtml(tr("bookings_empty"))}</p>`;
            return;
        }

        bookingsList.innerHTML = bookings
        .map((b) => {
            const isConfirmed = b.status === "confirmed";
            const statusText = isConfirmed ? tr("status_confirmed") : tr("status_cancelled");
            const extras = (b.extra_services || []).length
            ? b.extra_services
            .map(
                (ex) =>
                `<li>${escapeHtml(ex.quantity)}x ${escapeHtml(ex.name)} (€${Number(ex.unit_price).toFixed(2)})</li>`
            )
            .join("")
            : `<li class="muted-text">${escapeHtml(tr("no_extras"))}</li>`;

            return `
            <div class="booking-card">
            <div class="booking-card-head">
            <strong>${escapeHtml(tr("booking_id"))} #${escapeHtml(b.booking_id)}</strong>
            <span class="status-pill ${isConfirmed ? "confirmed" : "cancelled"}">${escapeHtml(statusText)}</span>
            </div>
            <div class="booking-meta">
            <div><strong>${escapeHtml(tr("room_label"))}:</strong> ${escapeHtml(b.category_name)} (n. ${escapeHtml(b.room_number)})</div>
            <div><strong>${escapeHtml(tr("dates_label"))}:</strong> ${escapeHtml(formatIsoDate(b.check_in_date))} – ${escapeHtml(formatIsoDate(b.check_out_date))}</div>
            <div><strong>${escapeHtml(tr("total_label"))}:</strong> €${Number(b.total_amount).toFixed(2)}</div>
            </div>
            <div class="booking-extras">
            <span class="summary-label">${escapeHtml(tr("extras_label"))}:</span>
            <ul>${extras}</ul>
            </div>
            </div>
            `;
        })
        .join("");
    } catch (err) {
        bookingsError.textContent = tr("connection_error", { msg: err.message });
        bookingsError.classList.remove("hidden");
        bookingsList.innerHTML = "";
    }
}

function openBookingsModal() {
    bookingsModal.classList.remove("hidden");
    loadBookings();
}

function closeBookingsModal() {
    bookingsModal.classList.add("hidden");
}

function openDeleteModal() {
    deleteError.classList.add("hidden");
    deleteError.textContent = "";
    deleteModal.classList.remove("hidden");
}

function closeDeleteModal() {
    deleteModal.classList.add("hidden");
}

langItBtn.addEventListener("click", () => setLanguage("it"));
langEnBtn.addEventListener("click", () => setLanguage("en"));

loginOpenBtn.addEventListener("click", () => openAuthModal("login"));
registerOpenBtn.addEventListener("click", () => openAuthModal("register"));
authCloseBtn.addEventListener("click", closeAuthModal);
authSwitchBtn.addEventListener("click", () =>
openAuthModal(authMode === "login" ? "register" : "login")
);
authModal.addEventListener("click", (e) => {
    if (e.target === authModal) closeAuthModal();
});

bookingsOpenBtn.addEventListener("click", openBookingsModal);
bookingsCloseBtn.addEventListener("click", closeBookingsModal);
bookingsDoneBtn.addEventListener("click", closeBookingsModal);
bookingsRefreshBtn.addEventListener("click", loadBookings);
bookingsModal.addEventListener("click", (e) => {
    if (e.target === bookingsModal) closeBookingsModal();
});

deleteAccountOpenBtn.addEventListener("click", openDeleteModal);
deleteCloseBtn.addEventListener("click", closeDeleteModal);
deleteCancelBtn.addEventListener("click", closeDeleteModal);
deleteModal.addEventListener("click", (e) => {
    if (e.target === deleteModal) closeDeleteModal();
});

document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
        if (!authModal.classList.contains("hidden")) closeAuthModal();
        if (!bookingsModal.classList.contains("hidden")) closeBookingsModal();
        if (!deleteModal.classList.contains("hidden")) closeDeleteModal();
    }
});

authForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    authError.classList.add("hidden");

    const isRegister = authMode === "register";
    const endpoint = isRegister ? "/api/auth/register" : "/api/auth/login";
    const payload = {
        session_id: sessionId,
        lang: currentLang,
        email: emailInput.value.trim(),
                          password: passwordInput.value,
    };
    if (isRegister) {
        payload.first_name = firstNameInput.value.trim();
        payload.last_name = lastNameInput.value.trim();
        if (phoneInput.value.trim()) {
            payload.phone = phoneInput.value.trim();
        }
    }

    authSubmitBtn.disabled = true;
    const originalLabel = authSubmitBtn.textContent;
    authSubmitBtn.textContent = isRegister ? tr("registering") : tr("signing_in");

    try {
        const res = await fetch(endpoint, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok) {
            showAuthError(data.error || tr("operation_failed"));
            return;
        }
        sessionId = data.session_id;
        localStorage.setItem("openconcierge_session_id", sessionId);
        updateAuthUI(data.user);
        authForm.reset();
        closeAuthModal();
        hasUserInteracted = true;
        const name = `${data.user.first_name} ${data.user.last_name}`;
        appendMessage(
            "bot",
            isRegister ? tr("register_success", { name }) : tr("login_success", { name })
        );
    } catch (err) {
        showAuthError(tr("connection_error", { msg: err.message }));
    } finally {
        authSubmitBtn.disabled = false;
        authSubmitBtn.textContent = originalLabel;
    }
});

deleteConfirmBtn.addEventListener("click", async () => {
    deleteError.classList.add("hidden");
    deleteConfirmBtn.disabled = true;
    deleteConfirmBtn.textContent = tr("deleting");

    try {
        const qs = `session_id=${encodeURIComponent(sessionId)}&lang=${encodeURIComponent(currentLang)}`;
        const res = await fetch(`/api/auth/account?${qs}`, { method: "DELETE" });
        const data = await res.json();
        if (!res.ok) {
            deleteError.textContent = data.error || tr("operation_failed");
            deleteError.classList.remove("hidden");
            return;
        }
        sessionId = data.session_id;
        localStorage.setItem("openconcierge_session_id", sessionId);
        updateAuthUI(null);
        closeDeleteModal();
        chatEl.innerHTML = "";
        hasUserInteracted = true;
        appendMessage("bot", tr("account_deleted"));
    } catch (err) {
        deleteError.textContent = tr("connection_error", { msg: err.message });
        deleteError.classList.remove("hidden");
    } finally {
        deleteConfirmBtn.disabled = false;
        deleteConfirmBtn.textContent = tr("delete_confirm_btn");
    }
});

logoutBtn.addEventListener("click", async () => {
    logoutBtn.disabled = true;
    try {
        const res = await fetch("/api/auth/logout", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ session_id: sessionId }),
        });
        const data = await res.json();
        sessionId = data.session_id;
        localStorage.setItem("openconcierge_session_id", sessionId);
        updateAuthUI(null);
        showWelcome();
    } finally {
        logoutBtn.disabled = false;
    }
});

formEl.addEventListener("submit", async (e) => {
    e.preventDefault();
    const message = inputEl.value.trim();
    if (!message) return;

                        hasUserInteracted = true;
    inputEl.value = "";
    appendMessage("user", message);
    const thinking = appendThinkingIndicator();
    sendBtn.disabled = true;
    inputEl.disabled = true;

    try {
        const res = await fetch("/api/chat", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ session_id: sessionId, message, lang: currentLang }),
        });
        const data = await res.json();
        thinking.stop();
        thinking.element.remove();
        if (!res.ok) {
            appendMessage("bot", data.error || tr("request_error"));
        } else {
            sessionId = data.session_id;
            localStorage.setItem("openconcierge_session_id", sessionId);
            updateAuthUI(data.user);
            appendMessage("bot", data.reply, {
                tool_calls: data.tool_calls,
                usage: data.usage,
            });
            if (data.pending_action) {
                appendPendingActionWidget(data.pending_action);
            }
        }
    } catch (err) {
        thinking.stop();
        thinking.element.remove();
        appendMessage("bot", tr("connection_error", { msg: err.message }));
    } finally {
        thinking.stop();
        sendBtn.disabled = false;
        inputEl.disabled = false;
        inputEl.focus();
    }
});

resetBtn.addEventListener("click", async () => {
    const res = await fetch("/api/reset", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId, lang: currentLang }),
    });
    const data = await res.json();
    sessionId = data.session_id;
    localStorage.setItem("openconcierge_session_id", sessionId);
    updateAuthUI(data.user);
    showWelcome();
});

(async function init() {
    await loadLocale(currentLang);
    applyTranslations();
    await loadHealth();
    await syncSession();
})();
