/* ==========================================================================
   Digital Literacy Portal - Accessibility, Kannada/Hindi/English Neural Speech,
   AI Screen Reader & Doubt Assistant, Quiz & Simulator JS
   ========================================================================== */

(function () {
    const SCALE_KEY = "dlp_font_scale";
    const CONTRAST_KEY = "dlp_high_contrast";
    const SPEED_KEY = "dlp_voice_speed";
    const MIN_SCALE = 0.85;
    const MAX_SCALE = 1.4;
    const STEP = 0.1;

    function getVoiceSpeed() {
        const val = parseFloat(localStorage.getItem(SPEED_KEY) || "0.8");
        return val === 1.0 ? 1.0 : 0.8;
    }

    function applyVoiceSpeed(speed) {
        const s = Number(speed) === 1.0 ? 1.0 : 0.8;
        localStorage.setItem(SPEED_KEY, String(s));
        document.querySelectorAll("[data-voice-speed]").forEach((btn) => {
            const bVal = parseFloat(btn.getAttribute("data-voice-speed") || "0.8");
            btn.classList.toggle("active", bVal === s);
        });
    }

    applyVoiceSpeed(getVoiceSpeed());
    document.querySelectorAll("[data-voice-speed]").forEach((btn) => {
        btn.addEventListener("click", () => {
            applyVoiceSpeed(parseFloat(btn.getAttribute("data-voice-speed") || "0.8"));
        });
    });

    // ----------------------------------------------------------------------
    // 1. Font Size Controls
    // ----------------------------------------------------------------------
    function applyFontScale(scale) {
        const clamped = Math.min(MAX_SCALE, Math.max(MIN_SCALE, Number(scale) || 1));
        document.documentElement.style.setProperty("--font-scale", clamped.toFixed(2));
        localStorage.setItem(SCALE_KEY, clamped.toFixed(2));
    }

    const savedScale = localStorage.getItem(SCALE_KEY);
    if (savedScale) {
        applyFontScale(parseFloat(savedScale));
    }

    function getCurrentScale() {
        const val = getComputedStyle(document.documentElement).getPropertyValue("--font-scale");
        return parseFloat(val) || 1;
    }

    document.querySelectorAll("[data-a11y-size]").forEach((btn) => {
        btn.addEventListener("click", () => {
            const action = btn.getAttribute("data-a11y-size");
            if (action === "increase") {
                applyFontScale(getCurrentScale() + STEP);
            } else if (action === "decrease") {
                applyFontScale(getCurrentScale() - STEP);
            } else {
                applyFontScale(1);
            }
        });
    });

    // ----------------------------------------------------------------------
    // 2. High Contrast Mode
    // ----------------------------------------------------------------------
    function applyContrast(enabled) {
        document.body.classList.toggle("high-contrast", enabled);
        localStorage.setItem(CONTRAST_KEY, enabled ? "1" : "0");
        document.querySelectorAll("[data-a11y-contrast]").forEach((btn) => {
            btn.classList.toggle("active", enabled);
            btn.setAttribute("aria-pressed", enabled ? "true" : "false");
        });
    }

    applyContrast(localStorage.getItem(CONTRAST_KEY) === "1");

    document.querySelectorAll("[data-a11y-contrast]").forEach((btn) => {
        btn.addEventListener("click", () => {
            applyContrast(!document.body.classList.contains("high-contrast"));
        });
    });

    // ----------------------------------------------------------------------
    // 3. Dual-Engine Multilingual Read Aloud (Neural /api/tts + Browser Fallback)
    // ----------------------------------------------------------------------
    const speechBanner = document.getElementById("speechStatusBanner");
    const speechStatusLabel = document.getElementById("speechStatusLabel");
    const pauseResumeBtn = document.getElementById("speechPauseResumeBtn");
    const stopSpeechBtn = document.getElementById("speechStopBtn");

    let cachedVoices = [];
    if ("speechSynthesis" in window) {
        const loadVoices = () => {
            cachedVoices = window.speechSynthesis.getVoices() || [];
        };
        loadVoices();
        window.speechSynthesis.onvoiceschanged = loadVoices;
    }

    function getHtmlLang() {
        const l = (document.documentElement.lang || "en").toLowerCase();
        return l === "kn" || l === "hi" || l === "ta" ? l : "en";
    }

    function getLangLocale() {
        const l = getHtmlLang();
        if (l === "kn") return "kn-IN";
        if (l === "hi") return "hi-IN";
        if (l === "ta") return "ta-IN";
        return "en-IN";
    }

    const ttsAudioCache = new Map();
    let currentAudio = null;
    let playbackToken = 0;
    let isPaused = false;
    let usingBrowserFallback = false;

    function updateSpeechUI(active, paused, customLabel) {
        if (speechBanner) {
            speechBanner.classList.toggle("visible", active);
        }
        if (speechStatusLabel && customLabel) {
            speechStatusLabel.textContent = customLabel;
        }
        if (pauseResumeBtn) {
            const pauseLabel = pauseResumeBtn.getAttribute("data-pause-label") || "Pause";
            const resumeLabel = pauseResumeBtn.getAttribute("data-resume-label") || "Resume";
            pauseResumeBtn.innerHTML = paused
                ? `<i class="bi bi-play-fill"></i> ${resumeLabel}`
                : `<i class="bi bi-pause-fill"></i> ${pauseLabel}`;
        }
    }

    function stopReading() {
        playbackToken += 1;
        isPaused = false;
        usingBrowserFallback = false;
        if (currentAudio) {
            currentAudio.pause();
            currentAudio.src = "";
            currentAudio = null;
        }
        if ("speechSynthesis" in window) {
            window.speechSynthesis.cancel();
        }
        updateSpeechUI(false, false);
    }

    function splitIntoSpeechChunks(text, maxLen = 420) {
        const cleaned = text.replace(/\s+/g, " ").trim();
        if (!cleaned) return [];
        const sentences = cleaned.split(/(?<=[.!?।])\s+/);
        const chunks = [];
        let buffer = "";
        for (const s of sentences) {
            if (!s) continue;
            if ((buffer + " " + s).trim().length <= maxLen) {
                buffer = (buffer + " " + s).trim();
            } else {
                if (buffer) chunks.push(buffer);
                if (s.length <= maxLen) {
                    buffer = s;
                } else {
                    for (let i = 0; i < s.length; i += maxLen) {
                        chunks.push(s.slice(i, i + maxLen));
                    }
                    buffer = "";
                }
            }
        }
        if (buffer) chunks.push(buffer);
        return chunks;
    }

    async function fetchTtsBlobUrl(text, lang) {
        const cacheKey = `${lang}::${text}`;
        if (ttsAudioCache.has(cacheKey)) {
            return ttsAudioCache.get(cacheKey);
        }
        const resp = await fetch("/api/tts", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ text, lang }),
        });
        if (!resp.ok) {
            throw new Error(`TTS HTTP ${resp.status}`);
        }
        const blob = await resp.blob();
        const url = URL.createObjectURL(blob);
        ttsAudioCache.set(cacheKey, url);
        return url;
    }

    function speakWithBrowserFallback(text, token) {
        if (!("speechSynthesis" in window)) {
            updateSpeechUI(false, false);
            return;
        }
        usingBrowserFallback = true;
        const locale = getLangLocale();
        const langPrefix = locale.slice(0, 2).toLowerCase();
        const utterance = new SpeechSynthesisUtterance(text);
        utterance.lang = locale;
        utterance.rate = getVoiceSpeed();

        const voices = cachedVoices.length ? cachedVoices : window.speechSynthesis.getVoices();
        const match =
            voices.find((v) => v.lang.toLowerCase() === locale.toLowerCase()) ||
            voices.find((v) => v.lang.toLowerCase().startsWith(langPrefix));
        if (match) {
            utterance.voice = match;
        }

        utterance.onstart = () => {
            if (token === playbackToken) updateSpeechUI(true, false);
        };
        utterance.onend = () => {
            if (token === playbackToken) {
                usingBrowserFallback = false;
                updateSpeechUI(false, false);
            }
        };
        utterance.onerror = () => {
            if (token === playbackToken) {
                usingBrowserFallback = false;
                updateSpeechUI(false, false);
            }
        };
        window.speechSynthesis.speak(utterance);
    }

    async function startReading(customText) {
        stopReading();
        const token = playbackToken;
        const lang = getHtmlLang();
        const targetEl = document.getElementById("readableContent") || document.querySelector("main");
        const rawText = (customText || (targetEl ? targetEl.innerText : "")).replace(/\s+/g, " ").trim();
        if (!rawText) return;

        const chunks = splitIntoSpeechChunks(rawText, 420);
        if (!chunks.length) return;

        updateSpeechUI(true, false, lang === "kn" ? "ಕನ್ನಡ ಧ್ವನಿಯಲ್ಲಿ ಓದಲಾಗುತ್ತಿದೆ..." : lang === "hi" ? "हिन्दी में पढ़कर सुनाया जा रहा है..." : "Reading aloud...");

        try {
            // Prefetch next chunk in parallel while playing current chunk
            let nextBlobPromise = fetchTtsBlobUrl(chunks[0], lang);

            for (let i = 0; i < chunks.length; i++) {
                if (token !== playbackToken) return;

                const audioUrl = await nextBlobPromise;
                if (token !== playbackToken) return;

                if (i + 1 < chunks.length) {
                    nextBlobPromise = fetchTtsBlobUrl(chunks[i + 1], lang);
                }

                await new Promise((resolve, reject) => {
                    const audio = new Audio(audioUrl);
                    audio.playbackRate = getVoiceSpeed();
                    currentAudio = audio;
                    audio.onended = () => resolve();
                    audio.onerror = () => reject(new Error("Audio playback failed"));
                    audio.play().catch(reject);
                });
            }

            if (token === playbackToken) {
                currentAudio = null;
                updateSpeechUI(false, false);
            }
        } catch (err) {
            if (token === playbackToken) {
                speakWithBrowserFallback(rawText, token);
            }
        }
    }

    document.querySelectorAll("[data-a11y-read]").forEach((btn) => {
        btn.addEventListener("click", () => startReading());
    });

    if (pauseResumeBtn) {
        pauseResumeBtn.addEventListener("click", () => {
            if (usingBrowserFallback && "speechSynthesis" in window) {
                if (window.speechSynthesis.paused || isPaused) {
                    window.speechSynthesis.resume();
                    isPaused = false;
                    updateSpeechUI(true, false);
                } else if (window.speechSynthesis.speaking) {
                    window.speechSynthesis.pause();
                    isPaused = true;
                    updateSpeechUI(true, true);
                }
                return;
            }
            if (!currentAudio) return;
            if (currentAudio.paused || isPaused) {
                currentAudio.play();
                isPaused = false;
                updateSpeechUI(true, false);
            } else {
                currentAudio.pause();
                isPaused = true;
                updateSpeechUI(true, true);
            }
        });
    }

    if (stopSpeechBtn) {
        stopSpeechBtn.addEventListener("click", stopReading);
    }

    window.addEventListener("beforeunload", stopReading);

    // ----------------------------------------------------------------------
    // 4. Tap-to-Read Screen Reader Mode
    // ----------------------------------------------------------------------
    let tapToReadEnabled = false;
    const tapToggleBtn = document.getElementById("tapToReadToggle");
    const drawerTapBtn = document.getElementById("drawerTapReadBtn");
    const tapOffBtn = document.getElementById("tapToReadOffBtn");
    const tapBanner = document.getElementById("tapToReadBanner");

    function setTapToRead(enabled) {
        tapToReadEnabled = enabled;
        document.body.classList.toggle("tap-to-read-on", enabled);
        if (tapToggleBtn) {
            tapToggleBtn.classList.toggle("active", enabled);
            tapToggleBtn.setAttribute("aria-pressed", enabled ? "true" : "false");
        }
        if (drawerTapBtn) {
            drawerTapBtn.classList.toggle("active", enabled);
        }
        if (tapBanner) {
            tapBanner.classList.toggle("d-none", !enabled);
        }
        if (!enabled) {
            document.querySelectorAll(".tap-reading-now").forEach((el) => el.classList.remove("tap-reading-now"));
        }
    }

    if (tapToggleBtn) {
        tapToggleBtn.addEventListener("click", () => setTapToRead(!tapToReadEnabled));
    }
    if (drawerTapBtn) {
        drawerTapBtn.addEventListener("click", () => setTapToRead(!tapToReadEnabled));
    }
    if (tapOffBtn) {
        tapOffBtn.addEventListener("click", () => setTapToRead(false));
    }

    const mainEl = document.querySelector("main");
    if (mainEl) {
        mainEl.addEventListener("click", (evt) => {
            if (!tapToReadEnabled) return;
            // Ignore clicks on buttons/links/form inputs unless they aren't navigating
            const target = evt.target.closest("h1, h2, h3, h4, p, .step-card, .practice-box, .quiz-question-card, .sim-phone-bubble, li");
            if (!target) return;
            if (evt.target.closest("a, button, input, select, textarea")) return;

            evt.preventDefault();
            document.querySelectorAll(".tap-reading-now").forEach((el) => el.classList.remove("tap-reading-now"));
            target.classList.add("tap-reading-now");
            startReading(target.innerText);
        });
    }

    // ----------------------------------------------------------------------
    // 5. AI Screen Reader & Doubt Assistant
    // ----------------------------------------------------------------------
    const aiForm = document.getElementById("aiAskForm");
    const aiInput = document.getElementById("aiQuestionInput");
    const aiChat = document.getElementById("aiChatMessages");
    const aiVoiceBtn = document.getElementById("aiVoiceInputBtn");
    const aiAutoRead = document.getElementById("aiAutoReadToggle");

    function getScreenContext() {
        const readable = document.getElementById("readableContent") || document.querySelector("main");
        const lessonId = readable ? readable.getAttribute("data-lesson-id") : null;
        const moduleId = readable ? readable.getAttribute("data-module-id") : null;
        const pageType = readable ? readable.getAttribute("data-page-type") : "";
        const snippet = readable ? readable.innerText.replace(/\s+/g, " ").trim().slice(0, 1800) : "";
        return {
            lesson_id: lessonId ? Number(lessonId) : null,
            module_id: moduleId ? Number(moduleId) : null,
            page_type: pageType || "",
            page_snippet: snippet,
        };
    }

    function appendChatMessage(text, isUser, relatedLesson) {
        if (!aiChat) return;
        const div = document.createElement("div");
        div.className = `ai-msg ${isUser ? "ai-msg-user" : "ai-msg-bot"}`;
        const p = document.createElement("div");
        p.textContent = text;
        div.appendChild(p);

        if (!isUser) {
            const actions = document.createElement("div");
            actions.className = "d-flex flex-wrap gap-2 mt-2";

            const listenBtn = document.createElement("button");
            listenBtn.type = "button";
            listenBtn.className = "btn btn-sm btn-outline-primary fw-bold";
            const listenLabel = aiChat.getAttribute("data-listen-label") || "Listen to Answer";
            listenBtn.innerHTML = `<i class="bi bi-volume-up-fill me-1"></i>${listenLabel}`;
            listenBtn.addEventListener("click", () => startReading(text));
            actions.appendChild(listenBtn);

            if (relatedLesson && relatedLesson.id) {
                const link = document.createElement("a");
                link.href = `/lesson/${relatedLesson.id}`;
                link.className = "btn btn-sm btn-outline-success fw-bold";
                const lessonLabel = aiChat.getAttribute("data-lesson-label") || "Open Related Lesson";
                link.innerHTML = `<i class="bi bi-book-open me-1"></i>${lessonLabel}: ${relatedLesson.title}`;
                actions.appendChild(link);

                if (relatedLesson.code) {
                    const wLink = document.createElement("a");
                    wLink.href = `/waylo?lesson=${encodeURIComponent(relatedLesson.code)}`;
                    wLink.className = "btn btn-sm btn-danger fw-bold";
                    wLink.innerHTML = `<i class="bi bi-record-circle-fill me-1"></i>Practice with Red Dot`;
                    actions.appendChild(wLink);
                }
            }
            div.appendChild(actions);
        }

        aiChat.appendChild(div);
        aiChat.scrollTop = aiChat.scrollHeight;
    }

    async function askAiAssistant(questionText) {
        const q = (questionText || "").trim();
        if (!q) return;

        appendChatMessage(q, true, null);
        if (aiInput) aiInput.value = "";

        const ctx = getScreenContext();
        try {
            const resp = await fetch("/api/assistant/ask", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    question: q,
                    lang: getHtmlLang(),
                    lesson_id: ctx.lesson_id,
                    module_id: ctx.module_id,
                    page_type: ctx.page_type,
                    page_snippet: ctx.page_snippet,
                }),
            });
            const data = await resp.json();
            if (!resp.ok) {
                appendChatMessage(data.error || "Sorry, please try asking again.", false, null);
                return;
            }
            appendChatMessage(data.answer, false, data.related_lesson || null);
            if (!aiAutoRead || aiAutoRead.checked) {
                startReading(data.answer);
            }
        } catch (err) {
            appendChatMessage("Unable to reach the assistant right now. Please try again.", false, null);
        }
    }

    if (aiForm) {
        aiForm.addEventListener("submit", (e) => {
            e.preventDefault();
            askAiAssistant(aiInput ? aiInput.value : "");
        });
    }

    document.querySelectorAll(".ai-quick-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
            const q = btn.getAttribute("data-q") || btn.textContent;
            askAiAssistant(q);
        });
    });

    // Voice Question Recognition (English / Kannada / Hindi)
    if (aiVoiceBtn) {
        const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (!SpeechRecognition) {
            aiVoiceBtn.disabled = true;
            aiVoiceBtn.title = "Voice typing requires Chrome or Edge.";
        } else {
            aiVoiceBtn.addEventListener("click", () => {
                stopReading();
                const rec = new SpeechRecognition();
                rec.lang = getLangLocale();
                rec.interimResults = false;
                rec.maxAlternatives = 1;

                aiVoiceBtn.classList.add("btn-danger");
                aiVoiceBtn.classList.remove("btn-outline-dark");

                rec.onresult = (event) => {
                    const transcript = event.results[0][0].transcript;
                    if (aiInput) aiInput.value = transcript;
                    askAiAssistant(transcript);
                };
                rec.onend = () => {
                    aiVoiceBtn.classList.remove("btn-danger");
                    aiVoiceBtn.classList.add("btn-outline-dark");
                };
                rec.onerror = () => {
                    aiVoiceBtn.classList.remove("btn-danger");
                    aiVoiceBtn.classList.add("btn-outline-dark");
                };
                rec.start();
            });
        }
    }

    // ----------------------------------------------------------------------
    // 6. Repeat Lesson Helper
    // ----------------------------------------------------------------------
    const repeatLessonBtn = document.getElementById("repeatLessonBtn");
    if (repeatLessonBtn) {
        repeatLessonBtn.addEventListener("click", () => {
            window.scrollTo({ top: 0, behavior: "smooth" });
            const steps = document.querySelectorAll(".step-card");
            steps.forEach((s) => s.classList.remove("step-highlighted"));
            if (steps.length > 0) {
                steps[0].classList.add("step-highlighted");
            }
            const lessonContainer = document.getElementById("readableContent");
            if (lessonContainer) {
                startReading(lessonContainer.innerText);
            }
        });
    }

    document.querySelectorAll(".step-card").forEach((card) => {
        card.addEventListener("click", () => {
            document.querySelectorAll(".step-card").forEach((c) => c.classList.remove("step-highlighted"));
            card.classList.add("step-highlighted");
        });
    });

    // ----------------------------------------------------------------------
    // 7. Interactive Quiz Immediate Feedback
    // ----------------------------------------------------------------------
    document.querySelectorAll(".quiz-question-card").forEach((card) => {
        const correctOpt = card.getAttribute("data-correct");
        const explanation = card.getAttribute("data-explanation") || "";
        const feedbackBox = card.querySelector(".instant-feedback");
        const correctMsg = card.getAttribute("data-correct-msg") || "Correct! Well done.";
        const wrongMsg = card.getAttribute("data-wrong-msg") || "Not quite right:";
        const labels = card.querySelectorAll(".quiz-option-label");

        card.querySelectorAll(".quiz-option-input").forEach((input) => {
            input.addEventListener("change", () => {
                const chosen = input.value;
                labels.forEach((lbl) => lbl.classList.remove("option-correct", "option-wrong"));

                const chosenLabel = input.closest(".quiz-option-label");
                const isRight = chosen === correctOpt;

                if (isRight) {
                    if (chosenLabel) chosenLabel.classList.add("option-correct");
                    if (feedbackBox) {
                        feedbackBox.className = "instant-feedback alert alert-success mt-3 mb-0";
                        feedbackBox.innerHTML = `<i class="bi bi-check-circle-fill me-2"></i><strong>${correctMsg}</strong><div class="mt-1">${explanation}</div>`;
                        feedbackBox.classList.remove("d-none");
                    }
                } else {
                    if (chosenLabel) chosenLabel.classList.add("option-wrong");
                    const rightInput = card.querySelector(`.quiz-option-input[value="${correctOpt}"]`);
                    if (rightInput && rightInput.closest(".quiz-option-label")) {
                        rightInput.closest(".quiz-option-label").classList.add("option-correct");
                    }
                    if (feedbackBox) {
                        feedbackBox.className = "instant-feedback alert alert-warning mt-3 mb-0";
                        feedbackBox.innerHTML = `<i class="bi bi-exclamation-circle-fill me-2"></i><strong>${wrongMsg}</strong><div class="mt-1">${explanation}</div>`;
                        feedbackBox.classList.remove("d-none");
                    }
                }
            });
        });
    });

    // ----------------------------------------------------------------------
    // 8. Scam Awareness Simulator & UPI Practice
    // ----------------------------------------------------------------------
    let simChecked = 0;
    let simCorrect = 0;
    const simScoreBadge = document.getElementById("simScoreDisplay");

    document.querySelectorAll(".sim-choice-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
            const card = btn.closest(".sim-scenario-card");
            if (!card) return;
            const scenarioId = Number(card.getAttribute("data-scenario-id"));
            const guess = btn.getAttribute("data-guess");
            const resultBox = card.querySelector(".sim-result-box");
            const alreadyScored = card.getAttribute("data-answered") === "1";

            try {
                const resp = await fetch("/simulator/check", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ scenario_id: scenarioId, guess: guess }),
                });
                const data = await resp.json();
                if (!resp.ok) return;

                if (!alreadyScored) {
                    simChecked += 1;
                    if (data.is_correct) simCorrect += 1;
                    card.setAttribute("data-answered", "1");
                    if (simScoreBadge) {
                        simScoreBadge.textContent = `${simCorrect} / ${simChecked}`;
                    }
                }

                const warningHeading = card.getAttribute("data-warning-label") || "Warning Signs:";
                const whyHeading = card.getAttribute("data-why-label") || "Why?";
                const badgeClass = data.is_correct ? "alert-success" : "alert-danger";
                const iconClass = data.is_correct ? "bi-check-circle-fill" : "bi-shield-exclamation";
                const verdictText =
                    data.actual === "scam"
                        ? (data.is_correct ? "Correct — This is a SCAM!" : "Watch out — This is actually a SCAM!")
                        : (data.is_correct ? "Correct — This message is SAFE." : "Actually, this message is SAFE.");

                resultBox.className = `sim-result-box alert ${badgeClass} mt-3 mb-0`;
                resultBox.innerHTML = `
                    <div class="fw-bold fs-5 mb-2"><i class="bi ${iconClass} me-2"></i>${verdictText}</div>
                    <p class="mb-2"><strong>${warningHeading}</strong> ${data.warning_signs}</p>
                    <p class="mb-0"><strong>${whyHeading}</strong> ${data.explanation}</p>
                `;
                resultBox.classList.remove("d-none");
            } catch (err) {
                console.error("Simulator check failed:", err);
            }
        });
    });

    document.querySelectorAll(".upi-sim-action").forEach((btn) => {
        btn.addEventListener("click", () => {
            const targetId = btn.getAttribute("data-target");
            const outcome = btn.getAttribute("data-outcome");
            const box = document.getElementById(targetId);
            if (!box) return;
            box.classList.remove("d-none", "alert-success", "alert-danger");
            if (outcome === "good") {
                box.classList.add("alert-success");
                box.innerHTML = `<i class="bi bi-check-circle-fill me-2"></i><strong>Well done!</strong> ${btn.getAttribute("data-msg")}`;
            } else {
                box.classList.add("alert-danger");
                box.innerHTML = `<i class="bi bi-exclamation-triangle-fill me-2"></i><strong>Be careful!</strong> ${btn.getAttribute("data-msg")}`;
            }
        });
    });

    window.DLP_SPEAK = startReading;
    window.DLP_GET_SPEED = getVoiceSpeed;
})();
