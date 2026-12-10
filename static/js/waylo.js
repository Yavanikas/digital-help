/* Waylo Interactive Practice Sandbox + Windows Vision JS */
(function () {
    const boot = window.WAYLO_BOOTSTRAP || {};
    const lang = boot.lang || "en";
    const lessonsMap = new Map((boot.lessons || []).map((l) => [l.id, l]));

    let plan = boot.initialPlan || (boot.lessons && boot.lessons[0]);
    let stepIndex = 0;
    let completed = false;
    let practiceMode = "guided"; // "guided" | "solo"
    let soloTimerId = null;
    let soloSeconds = 8;
    let soloMisclicks = 0;
    let soloRevealed = false;
    let agentConnected = false;

    // Sandbox UI states
    let activeScreen = "desktop";
    let startOpen = false;
    let wifiOpen = false;
    let darkMode = false;
    let wifiSelected = false;
    let wifiConnected = false;
    let chromePadlock = false;
    let chromeBookmarked = false;
    let waChatSelected = false;
    let waTyped = false;
    let waSent = false;
    let upiVerified = false;
    let upiPinChecked = false;
    let upiPaid = false;
    let digiSignedIn = false;
    let digiDocsOpen = false;

    const stageEl = document.getElementById("wayloStage");
    const windowLayer = document.getElementById("wayloWindowLayer");
    const redDotEl = document.getElementById("wayloRedDot");
    const redDotNum = document.getElementById("wayloRedDotNum");
    const redDotLabel = document.getElementById("wayloRedDotLabel");
    const doneOverlay = document.getElementById("wayloDoneOverlay");
    const soloBadge = document.getElementById("soloStatusBadge");

    function speakText(text) {
        if (!text) return;
        if (typeof window.DLP_SPEAK === "function") {
            window.DLP_SPEAK(text);
        } else if ("speechSynthesis" in window) {
            window.speechSynthesis.cancel();
            const u = new SpeechSynthesisUtterance(text);
            u.rate = Number(localStorage.getItem("dlp_voice_speed") || "0.75");
            window.speechSynthesis.speak(u);
        }
    }

    function getGeminiKey() {
        try {
            return sessionStorage.getItem("waylo_gemini_key") || "";
        } catch {
            return "";
        }
    }

    // ------------------------------------------------------------------
    // Windows Agent Bridge (localhost:8765)
    // ------------------------------------------------------------------
    const agentBadge = document.getElementById("wayloAgentBadge");
    async function pollAgent() {
        try {
            const res = await fetch("http://localhost:8765/health", { signal: AbortSignal.timeout(900) });
            agentConnected = res.ok;
        } catch {
            agentConnected = false;
        }
        if (agentBadge) {
            agentBadge.className = `badge rounded-pill px-3 py-2 fs-6 ${agentConnected ? "text-bg-success" : "text-bg-secondary"}`;
            agentBadge.textContent = agentConnected ? "🟢 Windows Agent Ready (8765)" : "Windows Agent Offline";
        }
    }
    pollAgent();
    setInterval(pollAgent, 3000);

    document.getElementById("wayloLaunchWinBtn")?.addEventListener("click", async () => {
        const alertBox = document.getElementById("wayloLaunchAlert");
        try {
            const speed = typeof window.DLP_GET_SPEED === "function" ? window.DLP_GET_SPEED() : 0.8;
            const res = await fetch("http://localhost:8765/start", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    task: plan.task,
                    language: lang,
                    voiceSpeed: speed,
                    apiKey: getGeminiKey(),
                    steps: plan.steps,
                }),
            });
            if (!res.ok) throw new Error("Agent error");
            if (alertBox) {
                alertBox.className = "alert alert-success mt-3 mb-0 fw-bold";
                alertBox.textContent = `✓ Red dot launched on your Windows screen for "${plan.task}"!`;
            }
        } catch {
            const modalEl = document.getElementById("wayloAgentModal");
            if (modalEl && window.bootstrap) {
                new window.bootstrap.Modal(modalEl).show();
            }
        }
    });

    // ------------------------------------------------------------------
    // Sandbox Screen Rendering & Solo Timer
    // ------------------------------------------------------------------
    function resetSandboxStates() {
        startOpen = false;
        wifiOpen = false;
        wifiSelected = false;
        wifiConnected = false;
        chromePadlock = false;
        chromeBookmarked = false;
        waChatSelected = false;
        waTyped = false;
        waSent = false;
        upiVerified = false;
        upiPinChecked = false;
        upiPaid = false;
        digiSignedIn = false;
        digiDocsOpen = false;
        const firstScreen = (plan.steps[0] && plan.steps[0].screen) || "desktop";
        activeScreen = firstScreen === "start_menu" || firstScreen === "wifi_quick_settings" ? "desktop" : firstScreen;
    }

    function syncScreenToCurrentStep() {
        const step = !completed ? plan.steps[stepIndex] : null;
        if (!step) return;
        if (step.screen === "start_menu") {
            startOpen = true;
            wifiOpen = false;
        } else if (step.screen === "wifi_quick_settings") {
            wifiOpen = true;
            startOpen = false;
        } else if (step.screen !== "desktop") {
            activeScreen = step.screen;
            startOpen = false;
            wifiOpen = false;
        } else {
            startOpen = false;
            wifiOpen = false;
            activeScreen = "desktop";
        }
    }

    function resetSoloWatch() {
        if (soloTimerId) clearInterval(soloTimerId);
        soloSeconds = 8;
        soloMisclicks = 0;
        soloRevealed = false;
        updateSoloBadge();

        if (practiceMode === "solo" && !completed) {
            soloTimerId = setInterval(() => {
                soloSeconds -= 1;
                if (soloSeconds <= 0) {
                    clearInterval(soloTimerId);
                    soloRevealed = true;
                    const st = plan.steps[stepIndex];
                    if (st) speakText(st.instruction);
                    positionRedDot();
                }
                updateSoloBadge();
            }, 1000);
        }
    }

    function updateSoloBadge() {
        if (!soloBadge) return;
        if (practiceMode !== "solo" || completed) {
            soloBadge.classList.add("d-none");
            return;
        }
        soloBadge.classList.remove("d-none");
        soloBadge.textContent = soloRevealed
            ? "💡 Hint active — click the pulsing red dot!"
            : `⏱ ${soloSeconds}s · Misclicks: ${soloMisclicks}/2`;
    }

    function registerMisclick() {
        if (practiceMode !== "solo" || completed || soloRevealed) return;
        soloMisclicks += 1;
        if (soloMisclicks >= 2) {
            soloRevealed = true;
            if (soloTimerId) clearInterval(soloTimerId);
            const st = plan.steps[stepIndex];
            if (st) speakText(st.instruction);
            positionRedDot();
        }
        updateSoloBadge();
    }

    function handleTargetClick(targetId, ev) {
        if (ev) ev.stopPropagation();
        const st = !completed ? plan.steps[stepIndex] : null;
        if (st && st.targetId === targetId) {
            advanceStep();
        } else {
            registerMisclick();
        }
    }

    function renderSandboxWindows() {
        if (!windowLayer || !stageEl) return;
        stageEl.style.background = darkMode
            ? "radial-gradient(circle at 30% 25%, #1e3a5f 0%, #0f172a 65%)"
            : "radial-gradient(circle at 25% 20%, #60a5fa 0%, #2563eb 50%, #1e3a8a 100%)";

        let html = "";

        if (activeScreen === "settings") {
            const bg = darkMode ? "bg-dark text-white border-secondary" : "bg-white text-dark";
            html += `
                <div class="waylo-app-win ${bg}">
                    <div class="d-flex h-100">
                        <div class="p-3 border-end" style="width: 170px;">
                            <div class="fw-bold mb-3">⚙️ Settings</div>
                            <div class="small opacity-75 mb-2">💻 System</div>
                            <button type="button" data-target-id="settings_personalization" class="btn btn-sm btn-primary w-100 text-start fw-bold">
                                🎨 Personalization
                            </button>
                        </div>
                        <div class="p-4 flex-grow-1">
                            <h4 class="h6 fw-bold mb-3">Personalization · Colors</h4>
                            <div class="d-flex gap-3">
                                <button type="button" data-action="light" class="btn btn-outline-secondary p-3 text-start">☀️ Light</button>
                                <button type="button" data-target-id="settings_dark_mode_card" class="btn btn-dark p-3 text-start fw-bold">🌙 Dark</button>
                            </div>
                        </div>
                    </div>
                </div>`;
        } else if (activeScreen === "chrome") {
            html += `
                <div class="waylo-app-win bg-white text-dark">
                    <div class="p-2 bg-light border-bottom d-flex align-items-center gap-2">
                        <button type="button" data-target-id="chrome_padlock_btn" class="btn btn-sm btn-success fw-bold">🔒 HTTPS</button>
                        <button type="button" data-target-id="chrome_address_bar" class="btn btn-sm btn-white border flex-grow-1 text-start bg-white">
                            https://www.digilocker.gov.in
                        </button>
                        <button type="button" data-target-id="chrome_bookmark_btn" class="btn btn-sm ${chromeBookmarked ? "btn-warning" : "btn-outline-secondary"} fw-bold">
                            ${chromeBookmarked ? "★ Saved" : "☆"}
                        </button>
                    </div>
                    <div class="p-4 text-center">
                        ${chromePadlock ? '<div class="alert alert-success py-2 small fw-bold">✓ Connection is secure (HTTPS Verified)</div>' : ""}
                        <div class="fw-bold mb-3">Trusted Quick Shortcuts</div>
                        <button type="button" data-target-id="chrome_digilocker_shortcut" class="btn btn-outline-primary p-3 rounded-4 fw-bold">
                            🪪 DigiLocker
                        </button>
                    </div>
                </div>`;
        } else if (activeScreen === "whatsapp") {
            html += `
                <div class="waylo-app-win bg-white text-dark">
                    <div class="d-flex h-100">
                        <div class="p-2 bg-light border-end" style="width: 180px;">
                            <div class="fw-bold text-success mb-2">💬 WhatsApp</div>
                            <button type="button" data-target-id="wa_chat_family" class="btn btn-sm ${waChatSelected ? "btn-success" : "btn-outline-success"} w-100 text-start fw-bold">
                                👩 Ananya (Daughter)
                            </button>
                        </div>
                        <div class="flex-grow-1 d-flex flex-column" style="background: #EFEAE2;">
                            <div class="bg-white p-2 border-bottom fw-bold small">${waChatSelected ? "Ananya (Daughter)" : "Select a chat"}</div>
                            <div class="p-3 flex-grow-1 small">
                                <div class="bg-white p-2 rounded-3 mb-2 shadow-sm" style="max-width: 75%;">Good morning! How are you today?</div>
                                ${waSent ? '<div class="bg-success-subtle p-2 rounded-3 ms-auto shadow-sm fw-semibold" style="max-width: 75%;">I am doing great! 😊</div>' : ""}
                            </div>
                            <div class="p-2 bg-light d-flex gap-2">
                                <button type="button" data-target-id="wa_message_input" class="btn btn-sm bg-white border flex-grow-1 text-start rounded-pill">
                                    ${waTyped ? "I am doing great!" : "Type a message…"}
                                </button>
                                <button type="button" data-target-id="wa_send_btn" class="btn btn-sm btn-success rounded-pill fw-bold px-3">Send ➤</button>
                            </div>
                        </div>
                    </div>
                </div>`;
        } else if (activeScreen === "upi_safe") {
            html += `
                <div class="waylo-app-win bg-white text-dark p-4 d-flex flex-column justify-content-center gap-2">
                    <div class="text-center fw-bold text-success small">🛡️ SAFE UPI CHECK · Ramesh Kirana Store (₹250)</div>
                    <button type="button" data-target-id="upi_verify_name" class="btn ${upiVerified ? "btn-success" : "btn-outline-secondary"} fw-bold text-start">
                        1. Verify Receiver Name: Ramesh Kirana Store ${upiVerified ? "✓" : ""}
                    </button>
                    <button type="button" data-target-id="upi_pin_rule" class="btn ${upiPinChecked ? "btn-success" : "btn-outline-warning text-dark"} fw-bold text-start">
                        2. Golden Rule: NEVER enter UPI PIN to receive money! ${upiPinChecked ? "✓" : ""}
                    </button>
                    <button type="button" data-target-id="upi_confirm_pay" class="btn btn-success fw-bold py-2">
                        ${upiPaid ? "✓ Safe Payment Completed!" : "3. Confirm Safe Payment (₹250)"}
                    </button>
                </div>`;
        } else if (activeScreen === "digilocker") {
            html += `
                <div class="waylo-app-win bg-white text-dark d-flex flex-column">
                    <div class="p-2 px-3 bg-primary text-white d-flex justify-content-between align-items-center">
                        <span class="fw-bold small">🪪 DigiLocker</span>
                        <button type="button" data-target-id="digi_signin_btn" class="btn btn-sm btn-light fw-bold">
                            ${digiSignedIn ? "✓ Signed In" : "Sign In"}
                        </button>
                    </div>
                    <div class="d-flex flex-grow-1">
                        <div class="p-2 bg-light border-end" style="width: 170px;">
                            <button type="button" data-target-id="digi_issued_docs" class="btn btn-sm ${digiDocsOpen ? "btn-primary" : "btn-outline-primary"} w-100 text-start fw-bold">
                                📄 Issued Documents
                            </button>
                        </div>
                        <div class="p-3 flex-grow-1 small">
                            ${digiDocsOpen ? '<div class="alert alert-success fw-bold mb-0">🪪 Aadhaar Card &amp; PAN Verified</div>' : "Sign in and open Issued Documents."}
                        </div>
                    </div>
                </div>`;
        }

        if (startOpen) {
            html += `
                <div class="waylo-flyout bg-white text-dark p-3 rounded-4 shadow-lg" style="left: 50%; transform: translateX(-50%); bottom: 54px; width: 260px;">
                    <div class="small fw-bold text-secondary mb-2">Start Menu</div>
                    <div class="d-flex gap-2">
                        <button type="button" data-target-id="start_settings" class="btn btn-light border flex-fill fw-bold py-2">⚙️<br><span class="small">Settings</span></button>
                        <button type="button" data-action="open-chrome" class="btn btn-light border flex-fill py-2">🌐<br><span class="small">Chrome</span></button>
                    </div>
                </div>`;
        }

        if (wifiOpen) {
            html += `
                <div class="waylo-flyout bg-white text-dark p-3 rounded-4 shadow-lg" style="right: 14px; bottom: 54px; width: 250px;">
                    <div class="small fw-bold mb-2">Quick Settings · Wi-Fi</div>
                    <div class="border rounded-3 p-2">
                        <button type="button" data-target-id="wifi_network_home" class="btn btn-sm btn-light w-100 text-start fw-bold">
                            📶 Home-WiFi-5G ${wifiConnected ? "(Connected)" : ""}
                        </button>
                        ${wifiSelected && !wifiConnected ? '<div class="text-end mt-2"><button type="button" data-target-id="wifi_connect_btn" class="btn btn-sm btn-primary fw-bold">Connect</button></div>' : ""}
                    </div>
                </div>`;
        }

        windowLayer.innerHTML = html;

        // Wire sandbox target buttons
        stageEl.querySelectorAll("[data-target-id]").forEach((btn) => {
            btn.onclick = (e) => {
                const tid = btn.getAttribute("data-target-id");
                if (tid === "start_btn") { startOpen = !startOpen; wifiOpen = false; }
                if (tid === "start_settings") { startOpen = false; activeScreen = "settings"; }
                if (tid === "settings_dark_mode_card") { darkMode = true; }
                if (tid === "taskbar_chrome") { startOpen = false; activeScreen = "chrome"; }
                if (tid === "chrome_padlock_btn") { chromePadlock = true; }
                if (tid === "chrome_bookmark_btn") { chromeBookmarked = true; }
                if (tid === "chrome_digilocker_shortcut") { activeScreen = "digilocker"; }
                if (tid === "taskbar_whatsapp") { startOpen = false; activeScreen = "whatsapp"; }
                if (tid === "wa_chat_family") { waChatSelected = true; }
                if (tid === "wa_message_input") { waTyped = true; }
                if (tid === "wa_send_btn") { waSent = true; }
                if (tid === "upi_verify_name") { upiVerified = true; }
                if (tid === "upi_pin_rule") { upiPinChecked = true; }
                if (tid === "upi_confirm_pay") { upiPaid = true; }
                if (tid === "digi_signin_btn") { digiSignedIn = true; }
                if (tid === "digi_issued_docs") { digiDocsOpen = true; }
                if (tid === "taskbar_wifi") { wifiOpen = !wifiOpen; startOpen = false; }
                if (tid === "wifi_network_home") { wifiSelected = true; }
                if (tid === "wifi_connect_btn") { wifiConnected = true; }
                handleTargetClick(tid, e);
                renderSandboxWindows();
                positionRedDot();
            };
        });
    }

    if (stageEl) {
        stageEl.addEventListener("click", (e) => {
            if (!e.target.closest("[data-target-id]")) {
                registerMisclick();
            }
        });
    }

    function positionRedDot() {
        if (!redDotEl || !stageEl) return;
        const step = !completed ? plan.steps[stepIndex] : null;
        const shouldShow = Boolean(step) && (practiceMode === "guided" || soloRevealed);

        if (!shouldShow) {
            redDotEl.classList.add("d-none");
            return;
        }

        const stageRect = stageEl.getBoundingClientRect();
        const targetEl = stageEl.querySelector(`[data-target-id="${step.targetId}"]`);
        let xPx = (step.x / 100) * stageRect.width;
        let yPx = (step.y / 100) * stageRect.height;

        if (targetEl) {
            const tRect = targetEl.getBoundingClientRect();
            if (tRect.width > 0 && tRect.height > 0) {
                xPx = tRect.left - stageRect.left + tRect.width / 2;
                yPx = tRect.top - stageRect.top + tRect.height / 2;
            }
        }

        redDotEl.style.left = `${xPx}px`;
        redDotEl.style.top = `${yPx}px`;
        redDotNum.textContent = String(step.index);
        redDotLabel.textContent = step.bilingualButton || step.buttonEnglish;
        redDotLabel.style.top = yPx > stageRect.height * 0.68 ? "-44px" : "36px";
        redDotEl.classList.remove("d-none");
    }

    function renderStepSidebar() {
        const list = document.getElementById("wayloStepList");
        const titleEl = document.getElementById("wayloPlanTitle");
        const sumEl = document.getElementById("wayloPlanSummary");
        const srcEl = document.getElementById("wayloPlanSource");
        const cntEl = document.getElementById("wayloSidebarCounter");

        if (titleEl) titleEl.textContent = plan.task;
        if (sumEl) sumEl.textContent = plan.summary || "";
        if (srcEl) {
            srcEl.textContent = plan.source === "groq"
                ? "⚡ Groq Llama 4 Plan"
                : plan.source === "gemini"
                ? "✨ Gemini AI Plan"
                : plan.source === "cache"
                ? "⚡ Cached Plan"
                : "📘 Lesson Bridge";
        }
        if (cntEl) cntEl.textContent = `${Math.min(stepIndex + 1, plan.steps.length)} / ${plan.steps.length}`;

        if (list) {
            list.innerHTML = "";
            plan.steps.forEach((st, idx) => {
                const isDone = completed || idx < stepIndex;
                const isCurrent = !completed && idx === stepIndex;
                const btn = document.createElement("button");
                btn.type = "button";
                btn.className = `btn text-start p-3 rounded-4 border-2 ${
                    isCurrent ? "border-danger bg-danger-subtle" : isDone ? "border-success bg-success-subtle" : "border-light-subtle bg-light"
                }`;
                btn.innerHTML = `
                    <div class="d-flex gap-2 align-items-start">
                        <span class="badge rounded-pill ${isCurrent ? "text-bg-danger" : isDone ? "text-bg-success" : "text-bg-secondary"}">${isDone ? "✓" : st.index}</span>
                        <div>
                            <div class="fw-bold small text-dark">${st.instruction}</div>
                            <span class="badge text-bg-light border border-danger text-danger mt-1">● ${st.bilingualButton}</span>
                        </div>
                    </div>`;
                btn.addEventListener("click", () => {
                    completed = false;
                    stepIndex = idx;
                    syncScreenToCurrentStep();
                    renderAll();
                    speakText(st.instruction);
                });
                list.appendChild(btn);
            });
        }

        const activeStep = !completed ? plan.steps[stepIndex] : null;
        const bar = document.getElementById("wayloActiveStepBar");
        if (bar) bar.classList.toggle("d-none", !activeStep);
        if (activeStep) {
            document.getElementById("wayloStepCounterBadge").textContent = `${activeStep.index} / ${plan.steps.length}`;
            document.getElementById("wayloBilingualChip").textContent = activeStep.bilingualButton;
            document.getElementById("wayloActiveInstruction").textContent = activeStep.instruction;
        }
        if (doneOverlay) doneOverlay.classList.toggle("d-none", !completed);
    }

    function renderAll() {
        renderSandboxWindows();
        renderStepSidebar();
        requestAnimationFrame(positionRedDot);
        resetSoloWatch();
    }

    function advanceStep() {
        if (completed) return;
        stepIndex += 1;
        if (stepIndex >= plan.steps.length) {
            completed = true;
            if (soloTimerId) clearInterval(soloTimerId);
            renderAll();
            speakText(`${plan.task} complete!`);
        } else {
            syncScreenToCurrentStep();
            renderAll();
            speakText(plan.steps[stepIndex].instruction);
        }
    }

    // ------------------------------------------------------------------
    // Controls, Ask Anything, Mic, & Modes
    // ------------------------------------------------------------------
    document.getElementById("modeGuidedBtn")?.addEventListener("click", () => {
        practiceMode = "guided";
        document.getElementById("modeGuidedBtn").className = "btn btn-sm btn-danger fw-bold px-3 py-2 rounded-3";
        document.getElementById("modeSoloBtn").className = "btn btn-sm btn-outline-dark fw-bold px-3 py-2 rounded-3";
        renderAll();
    });

    document.getElementById("modeSoloBtn")?.addEventListener("click", () => {
        practiceMode = "solo";
        document.getElementById("modeSoloBtn").className = "btn btn-sm btn-dark fw-bold px-3 py-2 rounded-3";
        document.getElementById("modeGuidedBtn").className = "btn btn-sm btn-outline-danger fw-bold px-3 py-2 rounded-3";
        renderAll();
    });

    document.getElementById("wayloPrevBtn")?.addEventListener("click", () => {
        completed = false;
        stepIndex = Math.max(0, stepIndex - 1);
        syncScreenToCurrentStep();
        renderAll();
        speakText(plan.steps[stepIndex].instruction);
    });
    document.getElementById("wayloNextBtn")?.addEventListener("click", advanceStep);
    document.getElementById("wayloResetBtn")?.addEventListener("click", () => {
        completed = false;
        stepIndex = 0;
        resetSandboxStates();
        renderAll();
        speakText(plan.steps[0].instruction);
    });
    document.getElementById("wayloReplayBtn")?.addEventListener("click", () => {
        completed = false;
        stepIndex = 0;
        resetSandboxStates();
        renderAll();
        speakText(plan.steps[0].instruction);
    });
    document.getElementById("wayloSpeakStepBtn")?.addEventListener("click", () => {
        const st = plan.steps[stepIndex];
        if (st) speakText(st.instruction);
    });

    document.querySelectorAll(".waylo-lesson-pill").forEach((pill) => {
        pill.addEventListener("click", () => {
            const found = lessonsMap.get(pill.getAttribute("data-lesson-id"));
            if (!found) return;
            plan = found;
            completed = false;
            stepIndex = 0;
            document.getElementById("wayloQueryInput").value = found.task;
            resetSandboxStates();
            renderAll();
            speakText(found.steps[0].instruction);
        });
    });

    async function submitAsk(overrideQ) {
        const input = document.getElementById("wayloQueryInput");
        const q = (overrideQ || input.value || "").trim();
        if (!q) return;
        const btn = document.getElementById("wayloPlanSubmitBtn");
        btn.disabled = true;
        try {
            const res = await fetch("/api/waylo-plan", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ query: q, lang, apiKey: getGeminiKey() }),
            });
            const data = await res.json();
            if (data.ok && data.plan) {
                plan = data.plan;
                completed = false;
                stepIndex = 0;
                resetSandboxStates();
                renderAll();
                if (plan.steps[0]) speakText(plan.steps[0].instruction);
            }
        } finally {
            btn.disabled = false;
        }
    }

    document.getElementById("wayloAskForm")?.addEventListener("submit", (e) => {
        e.preventDefault();
        submitAsk();
    });

    // Speech input mic
    const micBtn = document.getElementById("wayloMicBtn");
    const micStatus = document.getElementById("wayloMicStatus");
    if (micBtn) {
        micBtn.addEventListener("click", () => {
            const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
            if (!SpeechRec) {
                alert("Voice input works in Microsoft Edge or Google Chrome.");
                return;
            }
            const rec = new SpeechRec();
            rec.lang = lang === "kn" ? "kn-IN" : lang === "hi" ? "hi-IN" : lang === "ta" ? "ta-IN" : "en-IN";
            rec.interimResults = true;
            let heard = "";
            micStatus.classList.remove("d-none");
            rec.onresult = (ev) => {
                heard = Array.from(ev.results).map((r) => r[0].transcript).join("");
                document.getElementById("wayloQueryInput").value = heard;
            };
            rec.onend = () => {
                micStatus.classList.add("d-none");
                if (heard.trim().length > 2) submitAsk(heard.trim());
            };
            rec.onerror = () => micStatus.classList.add("d-none");
            rec.start();
        });
    }

    // Tab switching
    const sandboxPanel = document.getElementById("wayloSandboxPanel");
    const visionPanel = document.getElementById("wayloVisionPanel");
    const tabSandbox = document.getElementById("tabSandboxBtn");
    const tabVision = document.getElementById("tabVisionBtn");

    function setTab(which) {
        const isVision = which === "vision";
        sandboxPanel.classList.toggle("d-none", isVision);
        visionPanel.classList.toggle("d-none", !isVision);
        tabSandbox.className = `btn btn-elder fw-bold ${!isVision ? "btn-dark" : "btn-outline-dark"}`;
        tabVision.className = `btn btn-elder fw-bold ${isVision ? "btn-dark" : "btn-outline-dark"}`;
    }
    tabSandbox?.addEventListener("click", () => setTab("sandbox"));
    tabVision?.addEventListener("click", () => setTab("vision"));
    if (boot.initialMode === "screenshare") setTab("vision");

    // Gemini Key Save
    document.getElementById("wayloSaveKeyBtn")?.addEventListener("click", () => {
        const val = (document.getElementById("wayloGeminiInput").value || "").trim();
        try {
            if (val) sessionStorage.setItem("waylo_gemini_key", val);
            else sessionStorage.removeItem("waylo_gemini_key");
        } catch {}
        document.getElementById("wayloKeyBtnLabel").textContent = val ? "AI Vision Ready" : "AI Key (Groq/Gemini)";
        const modal = window.bootstrap?.Modal.getInstance(document.getElementById("wayloGeminiModal"));
        modal?.hide();
    });

    // ------------------------------------------------------------------
    // Live Screen-Share Vision
    // ------------------------------------------------------------------
    const vVideo = document.getElementById("visionVideo");
    const vPlaceholder = document.getElementById("visionPlaceholder");
    const vDot = document.getElementById("visionRedDot");
    const vDotLabel = document.getElementById("visionRedDotLabel");
    let vStream = null;
    let vTimer = null;
    let vPrevThumb = null;
    let vStepCount = 0;
    let vHistory = [];
    let vBusy = false;

    async function analyzeVisionFrame() {
        if (!vStream || vBusy || vVideo.videoWidth === 0) return;
        vBusy = true;
        try {
            const c = document.createElement("canvas");
            const scale = Math.min(1, 1280 / vVideo.videoWidth);
            c.width = Math.round(vVideo.videoWidth * scale);
            c.height = Math.round(vVideo.videoHeight * scale);
            c.getContext("2d").drawImage(vVideo, 0, 0, c.width, c.height);
            const b64 = c.toDataURL("image/jpeg", 0.72);

            const res = await fetch("/api/waylo-vision", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    task: document.getElementById("wayloQueryInput").value || plan.task,
                    imageBase64: b64,
                    lang,
                    currentStepIndex: vStepCount,
                    history: vHistory,
                    apiKey: getGeminiKey(),
                }),
            });
            const data = await res.json();
            const r = data.result;
            if (r) {
                vStepCount += 1;
                document.getElementById("visionResultBox").classList.remove("d-none");
                document.getElementById("visionResultTarget").textContent = r.targetLabel;
                document.getElementById("visionResultInstr").textContent = r.instruction;

                if (!r.isComplete) {
                    vDot.style.left = `${r.x}%`;
                    vDot.style.top = `${r.y}%`;
                    vDotLabel.textContent = r.targetLabel;
                    vDot.classList.remove("d-none");
                } else {
                    vDot.classList.add("d-none");
                }

                if (vHistory[vHistory.length - 1] !== r.instruction) {
                    vHistory.push(r.instruction);
                    speakText(r.instruction);
                }
            }
        } finally {
            vBusy = false;
        }
    }

    function stopScreenShare() {
        if (vTimer) clearInterval(vTimer);
        if (vStream) vStream.getTracks().forEach((t) => t.stop());
        vStream = null;
        vPrevThumb = null;
        vVideo.classList.add("d-none");
        vPlaceholder.classList.remove("d-none");
        vDot.classList.add("d-none");
        document.getElementById("visionAnalyzeBtn").classList.add("d-none");
        document.getElementById("visionStopShareBtn").classList.add("d-none");
        document.getElementById("visionAutoBadge").classList.add("d-none");
    }

    document.getElementById("visionStartShareBtn")?.addEventListener("click", async () => {
        try {
            vStream = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: false });
            vVideo.srcObject = vStream;
            vVideo.classList.remove("d-none");
            vPlaceholder.classList.add("d-none");
            document.getElementById("visionAnalyzeBtn").classList.remove("d-none");
            document.getElementById("visionStopShareBtn").classList.remove("d-none");
            document.getElementById("visionAutoBadge").classList.remove("d-none");
            vStream.getVideoTracks()[0].onended = stopScreenShare;
            vStepCount = 0;
            vHistory = [];
            setTimeout(analyzeVisionFrame, 900);

            const diffCanvas = document.createElement("canvas");
            diffCanvas.width = 64;
            diffCanvas.height = 36;
            vTimer = setInterval(() => {
                if (!vStream || vBusy || vVideo.videoWidth === 0) return;
                const dCtx = diffCanvas.getContext("2d", { willReadFrequently: true });
                dCtx.drawImage(vVideo, 0, 0, 64, 36);
                const cur = dCtx.getImageData(0, 0, 64, 36).data;
                if (vPrevThumb) {
                    let changed = 0;
                    for (let i = 0; i < cur.length; i += 4) {
                        if (Math.abs(cur[i] - vPrevThumb[i]) + Math.abs(cur[i + 1] - vPrevThumb[i + 1]) + Math.abs(cur[i + 2] - vPrevThumb[i + 2]) > 55) {
                            changed++;
                        }
                    }
                    if (changed / (cur.length / 4) > 0.025) {
                        vPrevThumb = new Uint8ClampedArray(cur);
                        analyzeVisionFrame();
                        return;
                    }
                }
                vPrevThumb = new Uint8ClampedArray(cur);
            }, 900);
        } catch {}
    });

    document.getElementById("visionAnalyzeBtn")?.addEventListener("click", analyzeVisionFrame);
    document.getElementById("visionStopShareBtn")?.addEventListener("click", stopScreenShare);

    // Boot sandbox
    resetSandboxStates();
    renderAll();
    window.addEventListener("resize", positionRedDot);
})();
