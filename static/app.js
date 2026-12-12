const titles = {
    home: "Главная",
    agents: "Агенты",
    memory: "Память",
    training: "Обучение",
    files: "Files / Файлы",
    knowledge: "База знаний",
    skills: "Skills / Навыки агентов",
    plugins: "Plugins / Интеграции",
    visualization: "Визуализация",
    history: "История",
    settings: "Настройки",
};

const navItems = document.querySelectorAll(".nav-item");
const pages = document.querySelectorAll(".page");
let skillsCache = [];
let agentsCache = [];
let pluginsCache = [];
let filesCache = [];
let chatFiles = [];
let selectedSkillId = null;
let creatingSkill = false;
let flowRunId = 0;
const browserUserId = getBrowserUserId();
let browserChatId = getBrowserChatId();

function browserAuthHeaders(json = false) {
    const headers = {};
    const token = localStorage.getItem("home_token");
    if (token) headers["Authorization"] = `Bearer ${token}`;
    if (json) headers["Content-Type"] = "application/json";
    return headers;
}

function getBrowserUserId() {
    let userId = sessionStorage.getItem("agent-pulse-user-id");
    if (!userId) {
        userId = window.crypto?.randomUUID
            ? window.crypto.randomUUID()
            : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
        sessionStorage.setItem("agent-pulse-user-id", userId);
    }
    return userId;
}

function getBrowserChatId() {
    let chatId = sessionStorage.getItem("agent-pulse-chat-id");
    if (!chatId) {
        chatId = createChatId();
        sessionStorage.setItem("agent-pulse-chat-id", chatId);
    }
    return chatId;
}

function createChatId() {
    return window.crypto?.randomUUID
        ? window.crypto.randomUUID()
        : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function showPage(pageName) {
    navItems.forEach((item) => {
        item.classList.toggle("active", item.dataset.page === pageName);
    });
    pages.forEach((page) => {
        page.classList.toggle("active", page.id === `page-${pageName}`);
    });
    document.getElementById("page-title").textContent =
        titles[pageName] || "АгентПульс";
}

function renderSelectedPluginTools(event) {
    const container = document.getElementById("selected-plugin-tools");
    container.innerHTML = "";
    if (!event.tool_ids || !event.tool_ids.length) {
        container.textContent = "Нет подходящих подключённых инструментов.";
        return;
    }
    event.tool_ids.forEach((toolId) => {
        const tag = document.createElement("span");
        tag.className = "selected-skill-tag";
        tag.textContent = toolId;
        container.appendChild(tag);
    });
}

navItems.forEach((item) => {
    item.addEventListener("click", () => showPage(item.dataset.page));
});

document.querySelector(".brand").addEventListener("click", () => showPage("home"));

function escapeHtml(value) {
    const element = document.createElement("div");
    element.textContent = String(value);
    return element.innerHTML;
}

function createAgentCard(agent) {
    const card = document.createElement("article");
    card.className = "agent-card";
    card.innerHTML = `
        <div class="agent-card-icon">${escapeHtml(agent.name.slice(0, 2).toUpperCase())}</div>
        <div>
            <strong>${escapeHtml(agent.title)}</strong>
            <p>${escapeHtml(agent.description)}</p>
        </div>
    `;
    return card;
}

async function loadAgents() {
    try {
        const response = await fetch("/api/agents");
        if (!response.ok) throw new Error("Не удалось загрузить агентов");
        const data = await response.json();
        populateSkillAgents(data.agents);
        populateFileAgents(data.agents);
        populatePluginAgentOptions(["travel"]);
        renderFlowAgents(data.agents);

        const grid = document.getElementById("agent-grid");
        const pageGrid = document.getElementById("agents-page-grid");
        grid.innerHTML = "";
        pageGrid.innerHTML = "";

        data.agents.forEach((agent) => {
            grid.appendChild(createAgentCard(agent));
            pageGrid.appendChild(createAgentCard(agent));
        });
        document.getElementById("agent-count").textContent = data.agents.length;
        renderPlugins();
    } catch (error) {
        document.getElementById("health-status").textContent = "Агенты недоступны";
    }
}

async function loadHealth() {
    try {
        const response = await fetch("/api/health");
        const data = await response.json();
        const status = document.getElementById("health-status");
        status.textContent = data.gemini_configured
            ? "Ключ Gemini настроен"
            : "Не задан ключ Gemini";
    } catch (error) {
        document.getElementById("health-status").textContent = "Система недоступна";
    }
}

function populateSkillAgents(agents) {
    agentsCache = agents;
    const select = document.getElementById("skill-agent");
    const selectedSkill = skillsCache.find((skill) => skill.id === selectedSkillId);
    const previousValue = selectedSkill?.agent || select.value || "sales";
    select.innerHTML = "";
    agents.forEach((agent) => {
        const option = document.createElement("option");
        option.value = agent.name;
        option.textContent = agent.title;
        select.appendChild(option);
    });
    if (agents.some((agent) => agent.name === previousValue)) {
        select.value = previousValue;
    }
    populatePluginAgentOptions();
}

function createSkillCard(skill) {
    const item = document.createElement("article");
    item.className = "skill-item";

    const select = document.createElement("button");
    select.className = "skill-select";
    select.type = "button";
    select.classList.toggle("active", skill.id === selectedSkillId);
    select.innerHTML = `
        <strong>${escapeHtml(skill.name)}</strong>
        <span>${escapeHtml(skill.agent)} · ${escapeHtml(skill.category)}</span>
        <small>${escapeHtml(skill.description)}</small>
    `;
    select.addEventListener("click", () => setSkillEditor(skill));

    const toggle = document.createElement("button");
    toggle.className = `skill-toggle${skill.enabled ? " enabled" : ""}`;
    toggle.type = "button";
    toggle.textContent = skill.enabled ? "Включён" : "Выключен";
    toggle.setAttribute("aria-pressed", String(skill.enabled));
    toggle.addEventListener("click", () => toggleSkill(skill));

    item.append(select, toggle);
    return item;
}

function setSkillEditor(skill) {
    selectedSkillId = skill ? skill.id : null;
    creatingSkill = !skill;

    document.getElementById("skill-editor-title").textContent =
        skill ? `Редактирование: ${skill.name}` : "Новый навык";
    document.getElementById("skill-agent").value = skill ? skill.agent : "sales";
    document.getElementById("skill-agent").disabled = Boolean(skill);
    document.getElementById("skill-category").value = skill ? skill.category : "";
    document.getElementById("skill-category").disabled = Boolean(skill);
    document.getElementById("skill-name").value = skill ? skill.name : "";
    document.getElementById("skill-description").value =
        skill ? skill.description : "";
    document.getElementById("skill-keywords").value =
        skill ? skill.keywords.join(", ") : "";
    document.getElementById("skill-instruction").value =
        skill ? skill.instruction : "";
    document.getElementById("skill-enabled").checked =
        skill ? skill.enabled : true;
    document.getElementById("skill-status").textContent = "";
    document.getElementById("skill-save-button").textContent =
        skill ? "Сохранить изменения" : "Создать навык";
    renderSkills();
}

function renderSkills() {
    const list = document.getElementById("skills-list");
    list.innerHTML = "";
    if (!skillsCache.length) {
        list.textContent = "Навыки пока не созданы.";
        return;
    }
    skillsCache.forEach((skill) => list.appendChild(createSkillCard(skill)));
}

async function loadSkills() {
    const list = document.getElementById("skills-list");
    try {
        const response = await fetch("/api/skills");
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Не удалось загрузить навыки");
        skillsCache = data.skills;
        renderSkills();
        if (!selectedSkillId && skillsCache.length) {
            setSkillEditor(skillsCache[0]);
        }
    } catch (error) {
        list.textContent = error.message || "Не удалось загрузить навыки.";
    }
}

function renderFlowAgents(agents) {
    const list = document.getElementById("flow-agents");
    list.innerHTML = "";
    agents.forEach((agent) => {
        const node = document.createElement("article");
        node.className = "flow-agent";
        node.dataset.agent = agent.name;
        node.textContent = agent.title;
        list.appendChild(node);
    });
}

function resetWorkflow() {
    document.querySelectorAll(".flow-node").forEach((node) => {
        node.classList.remove("is-active", "is-complete", "is-idle", "is-failed");
    });
    document.querySelectorAll(".flow-agent").forEach((node) => {
        node.classList.remove("is-selected", "is-failed");
    });
    document.getElementById("selected-skills").textContent =
        "Навыки появятся здесь после маршрутизации.";
    document.getElementById("selected-plugin-tools").textContent =
        "Внешние инструменты не выбраны.";
    document.getElementById("trace-events").innerHTML = "";
}

function startWorkflow() {
    flowRunId += 1;
    resetWorkflow();
    document.getElementById("flow-user").classList.add("is-complete");
    document.getElementById("flow-coordinator").classList.add("is-active");
    document.getElementById("visual-state").textContent =
        "Запрос выполняется; ожидаем трассу Coordinator";
}

function showWorkflowError() {
    document.getElementById("flow-coordinator").classList.remove("is-active");
    document.getElementById("flow-coordinator").classList.add("is-failed");
    document.getElementById("visual-state").textContent =
        "Не удалось получить трассу обработки";
    document.getElementById("trace-events").textContent =
        "Нет ответа от сервера. Проверьте соединение и повторите запрос.";
}

function appendTraceEvent(event) {
    const list = document.getElementById("trace-events");
    const item = document.createElement("li");
    item.className = `trace-event ${event.status}`;

    const state = document.createElement("span");
    state.className = "trace-status";
    state.textContent = {
        complete: "готово",
        failed: "ошибка",
        idle: "ожидание",
        skipped: "пропуск",
        running: "выполняется",
    }[event.status] || event.status;

    const content = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = event.label || event.stage;
    const detail = document.createElement("p");
    const skillIds = Array.isArray(event.skill_ids) && event.skill_ids.length
        ? ` · ${event.skill_ids.join(", ")}`
        : "";
    detail.textContent = `${event.detail || ""}${skillIds}`;
    content.append(title, detail);
    item.append(state, content);
    list.appendChild(item);
}

function setSelectedAgent(agent, status) {
    document.querySelectorAll(".flow-agent").forEach((node) => {
        node.classList.toggle("is-selected", node.dataset.agent === agent);
        node.classList.toggle(
            "is-failed",
            node.dataset.agent === agent && status === "failed",
        );
    });
}

function renderSelectedSkills(event) {
    const container = document.getElementById("selected-skills");
    container.innerHTML = "";
    if (!event.skill_ids || !event.skill_ids.length) {
        container.textContent = "Нет подходящих включённых Skills.";
        return;
    }
    event.skill_ids.forEach((skillId) => {
        const tag = document.createElement("span");
        tag.className = "selected-skill-tag";
        tag.textContent = skillId;
        container.appendChild(tag);
    });
}

function delay(milliseconds) {
    return new Promise((resolve) => window.setTimeout(resolve, milliseconds));
}

async function renderWorkflow(trace, success = true) {
    const currentRun = ++flowRunId;
    resetWorkflow();
    const events = Array.isArray(trace) ? trace : [];
    if (!events.length) {
        document.getElementById("visual-state").textContent =
            "Трасса запроса недоступна";
        document.getElementById("trace-events").textContent =
            "Сервер не вернул данные о прохождении запроса.";
        return;
    }

    document.getElementById("visual-state").textContent =
        "Воспроизведение фактических событий...";
    const nodeByStage = {
        request: ["flow-user"],
        routing: ["flow-coordinator"],
        context: ["flow-context"],
        skills: ["flow-skills"],
        plugins: ["flow-plugins"],
        agent: ["flow-agent"],
        provider: ["flow-ai"],
        fallback: ["flow-coordinator", "flow-agent"],
        memory: ["flow-memory"],
        feedback: ["flow-feedback"],
        training: ["flow-training"],
    };

    for (const event of events) {
        if (currentRun !== flowRunId) return;
        const nodes = (nodeByStage[event.stage] || [])
            .map((id) => document.getElementById(id))
            .filter(Boolean);
        nodes.forEach((node) => node.classList.add("is-active"));

        if (event.stage === "routing" && event.agent !== "general") {
            setSelectedAgent(event.agent, "complete");
        } else if (event.stage === "agent" && event.agent !== "general") {
            setSelectedAgent(event.agent, event.status);
        }
        if (event.stage === "skills") renderSelectedSkills(event);
        if (event.stage === "plugins") renderSelectedPluginTools(event);
        appendTraceEvent(event);
        await delay(event.status === "idle" || event.status === "skipped" ? 100 : 240);
        if (currentRun !== flowRunId) return;

        const statusClass = event.status === "failed"
            ? "is-failed"
            : (event.status === "idle" || event.status === "skipped"
                ? "is-idle"
                : "is-complete");
        nodes.forEach((node) => {
            node.classList.remove("is-active");
            node.classList.add(statusClass);
        });
    }

    document.getElementById("visual-state").textContent = success
        ? "Последний запрос обработан"
        : "Последний запрос завершился ошибкой";
}

async function toggleSkill(skill) {
    try {
        const response = await fetch("/api/skills", {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ id: skill.id, enabled: !skill.enabled }),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Не удалось изменить навык");
        const updated = data.skill;
        skillsCache = skillsCache.map((item) =>
            item.id === updated.id ? updated : item
        );
        renderSkills();
        if (selectedSkillId === updated.id) setSkillEditor(updated);
    } catch (error) {
        document.getElementById("skill-status").textContent =
            error.message || "Не удалось изменить навык.";
    }
}

document.getElementById("new-skill").addEventListener("click", () => {
    setSkillEditor(null);
});

document.getElementById("skill-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = {
        agent: document.getElementById("skill-agent").value,
        category: document.getElementById("skill-category").value,
        name: document.getElementById("skill-name").value,
        description: document.getElementById("skill-description").value,
        keywords: document.getElementById("skill-keywords").value
            .split(",").map((item) => item.trim()).filter(Boolean),
        instruction: document.getElementById("skill-instruction").value,
        enabled: document.getElementById("skill-enabled").checked,
    };

    const saveButton = document.getElementById("skill-save-button");
    const status = document.getElementById("skill-status");
    saveButton.disabled = true;
    status.textContent = "Сохранение...";
    try {
        const editingId = selectedSkillId;
        const body = creatingSkill ? payload : { ...payload, id: editingId };
        const response = await fetch("/api/skills", {
            method: creatingSkill ? "POST" : "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Не удалось сохранить навык");
        await loadSkills();
        setSkillEditor(data.skill);
        status.textContent = "Изменения сохранены.";
    } catch (error) {
        status.textContent = error.message || "Не удалось сохранить навык.";
    } finally {
        saveButton.disabled = false;
    }
});

function appendMessage(role, text, agentName) {
    const messages = document.getElementById("messages");
    const article = document.createElement("article");
    article.className = `message ${role}`;

    const avatar = role === "user" ? "Я" : "AP";
    const meta = role === "assistant" && agentName
        ? `<div class="message-meta">Агент: ${escapeHtml(agentName)}</div>`
        : "";

    article.innerHTML = `
        <div class="message-avatar">${avatar}</div>
        <div class="message-content">
            <p>${escapeHtml(text)}</p>
            ${meta}
        </div>
    `;
    messages.appendChild(article);
    messages.scrollTop = messages.scrollHeight;
}

function appendPluginConfirmation(pending) {
    const messages = document.getElementById("messages");
    const card = document.createElement("div");
    card.className = "plugin-confirm-card";
    const explanation = document.createElement("p");
    explanation.textContent =
        `Плагин запрашивает подтверждение действия: ${pending.plugin_id}/${pending.tool_name}.`;
    const approve = document.createElement("button");
    approve.className = "primary-button";
    approve.type = "button";
    approve.textContent = "Подтвердить действие";
    const reject = document.createElement("button");
    reject.className = "secondary-button";
    reject.type = "button";
    reject.textContent = "Отклонить";
    const status = document.createElement("span");
    status.setAttribute("role", "status");

    async function resolve(approved) {
        approve.disabled = true;
        reject.disabled = true;
        status.textContent = "Обработка...";
        try {
            const response = await fetch("/api/plugins/confirm", {
                method: "POST",
                headers: browserAuthHeaders(true),
                body: JSON.stringify({
                    pending_id: pending.id,
                    approve: approved,
                }),
            });
            const data = await response.json();
            if (!response.ok) throw new Error(data.detail || "Не удалось обработать решение");
            status.textContent = approved
                ? "Подтверждено; результат добавлен в чат."
                : "Действие отклонено.";
            if (approved) {
                appendMessage(
                    "assistant",
                    `Результат действия:\n${JSON.stringify(data.result, null, 2)}`,
                    "Plugin Manager",
                );
            }
        } catch (error) {
            status.textContent = error.message || "Не удалось обработать подтверждение.";
            approve.disabled = false;
            reject.disabled = false;
        }
    }

    approve.addEventListener("click", () => resolve(true));
    reject.addEventListener("click", () => resolve(false));
    card.append(explanation, approve, reject, status);
    messages.appendChild(card);
    messages.scrollTop = messages.scrollHeight;
}

const form = document.getElementById("chat-form");
const input = document.getElementById("chat-input");
const sendButton = form.querySelector("button");

input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        form.requestSubmit();
    }
});

input.addEventListener("input", () => {
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight, 140)}px`;
});

form.addEventListener("submit", async (event) => {
    event.preventDefault();

    const message = input.value.trim();
    if (!message) return;

    const attachmentLabel = chatFiles.length
        ? `\n[Файлы: ${chatFiles.map((file) => file.filename).join(", ")}]`
        : "";
    appendMessage("user", message + attachmentLabel);
    input.value = "";
    input.style.height = "auto";
    sendButton.disabled = true;
    startWorkflow();

    try {
        const response = await fetch("/api/chat", {
            method: "POST",
            headers: browserAuthHeaders(true),
            body: JSON.stringify({
                message,
                chat_id: browserChatId,
                file_ids: chatFiles.map((file) => file.id),
            }),
        });

        const data = await response.json();
        if (Array.isArray(data.trace)) renderWorkflow(data.trace, data.success);
        if (!response.ok) {
            throw new Error(data.detail || "Не удалось получить ответ");
        }

        appendMessage(
            "assistant",
            (!data.success && data.details)
                ? data.details
                : (data.response || "Ответ не получен."),
            data.agent,
        );
        if (data.pending_action) appendPluginConfirmation(data.pending_action);
    } catch (error) {
        showWorkflowError();
        appendMessage("assistant", error.message || "Произошла ошибка.");
    } finally {
        sendButton.disabled = false;
        input.focus();
    }
});

document.getElementById("clear-chat").addEventListener("click", () => {
    const messages = document.getElementById("messages");
    browserChatId = createChatId();
    sessionStorage.setItem("agent-pulse-chat-id", browserChatId);
    chatFiles = [];
    renderChatFiles();
    messages.innerHTML = `
        <article class="message assistant">
            <div class="message-avatar">AP</div>
            <div class="message-content">
                <p>Чат очищен. Чем можем помочь?</p>
            </div>
        </article>
    `;
});

loadAgents();
loadHealth();
loadSkills();
loadPlugins();

function pluginAdminHeaders(json = false) {
    const headers = {};
    const token = document.getElementById("plugin-admin-token").value.trim();
    if (token) headers["X-Plugin-Admin-Token"] = token;
    if (json) headers["Content-Type"] = "application/json";
    return headers;
}

async function pluginAdminRequest(url, options = {}) {
    const response = await fetch(url, {
        ...options,
        headers: {
            ...pluginAdminHeaders(Boolean(options.body)),
            ...(options.headers || {}),
        },
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Операция с плагином не выполнена.");
    return data;
}

function setPluginStatus(message, failed = false) {
    const status = document.getElementById("plugin-status");
    status.textContent = message;
    status.classList.toggle("error", failed);
}

function populatePluginAgentOptions(selected = []) {
    const select = document.getElementById("plugin-agents");
    if (!select) return;
    const current = selected.length
        ? selected
        : Array.from(select.selectedOptions).map((option) => option.value);
    select.innerHTML = "";
    agentsCache.forEach((agent) => {
        const option = document.createElement("option");
        option.value = agent.name;
        option.textContent = agent.title;
        option.selected = current.includes(agent.name);
        select.appendChild(option);
    });
}

function pluginButton(label, action, className = "secondary-button") {
    const button = document.createElement("button");
    button.className = className;
    button.type = "button";
    button.textContent = label;
    button.addEventListener("click", action);
    return button;
}

async function loadPlugins() {
    const list = document.getElementById("plugin-list");
    try {
        const response = await fetch("/api/plugins");
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Не удалось загрузить каталог");
        pluginsCache = data.plugins;
        renderPlugins();
    } catch (error) {
        list.textContent = error.message || "Не удалось загрузить каталог.";
    }
}

function renderPlugins() {
    const list = document.getElementById("plugin-list");
    if (!list) return;
    list.innerHTML = "";
    if (!pluginsCache.length) {
        list.textContent = "Плагины ещё не зарегистрированы. Добавьте MCP- или REST-интеграцию.";
        return;
    }

    pluginsCache.forEach((plugin) => {
        const card = document.createElement("article");
        card.className = "plugin-card";
        const heading = document.createElement("div");
        heading.className = "plugin-card-heading";
        const title = document.createElement("div");
        const name = document.createElement("strong");
        name.textContent = plugin.name;
        const summary = document.createElement("p");
        summary.textContent = `${plugin.id} · ${plugin.protocol} · ${plugin.auth_type}`;
        title.append(name, summary);
        const status = document.createElement("span");
        status.className = `plugin-badge ${plugin.connected ? "connected" : "disconnected"}`;
        status.textContent = plugin.connected ? "Подключён" : "Отключён";
        heading.append(title, status);

        const description = document.createElement("p");
        description.className = "plugin-description";
        description.textContent = plugin.description;
        const authStatus = document.createElement("p");
        authStatus.className = "plugin-auth-status";
        authStatus.textContent = plugin.auth_type === "none"
            ? "Авторизация не требуется."
            : (plugin.authorized
                ? "Секрет сохранён в зашифрованном виде."
                : "Требуется авторизация или секрет.");

        const assignment = document.createElement("label");
        assignment.className = "plugin-field";
        assignment.textContent = "Разрешённые агенты";
        const agentSelect = document.createElement("select");
        agentSelect.multiple = true;
        agentSelect.size = Math.min(Math.max(agentsCache.length, 2), 5);
        agentsCache.forEach((agent) => {
            const option = document.createElement("option");
            option.value = agent.name;
            option.textContent = agent.title;
            option.selected = plugin.agents.includes(agent.name);
            agentSelect.appendChild(option);
        });
        assignment.appendChild(agentSelect);

        const actions = document.createElement("div");
        actions.className = "plugin-actions";
        actions.appendChild(pluginButton(
            plugin.connected ? "Отключить" : "Подключить",
            () => runPluginAction(
                plugin,
                plugin.connected ? "disconnect" : "connect",
            ),
            plugin.connected ? "secondary-button" : "primary-button",
        ));
        actions.appendChild(pluginButton(
            "Проверить",
            () => runPluginAction(plugin, "check"),
        ));
        actions.appendChild(pluginButton(
            "Сохранить доступ",
            async () => {
                const secret = secretInput.value;
                if (!secret) {
                    setPluginStatus("Введите новое значение секрета.", true);
                    return;
                }
                try {
                    await pluginAdminRequest(`/api/plugins/${encodeURIComponent(plugin.id)}/secret`, {
                        method: "PUT",
                        body: JSON.stringify({
                            name: plugin.auth_type === "oauth2"
                                ? "oauth_client_secret"
                                : "api_key",
                            value: secret,
                        }),
                    });
                    secretInput.value = "";
                    setPluginStatus("Секрет сохранён зашифрованным; значение не возвращается.");
                    await loadPlugins();
                } catch (error) {
                    setPluginStatus(error.message, true);
                }
            },
        ));
        if (plugin.auth_type === "oauth2") {
            actions.appendChild(pluginButton(
                "Авторизовать OAuth",
                async () => {
                    try {
                        const data = await pluginAdminRequest(
                            `/api/plugins/${encodeURIComponent(plugin.id)}/oauth/start`,
                            { method: "POST" },
                        );
                        window.location.assign(data.authorization_url);
                    } catch (error) {
                        setPluginStatus(error.message, true);
                    }
                },
                "primary-button",
            ));
        }
        actions.appendChild(pluginButton(
            "Удалить",
            async () => {
                if (!window.confirm(`Удалить плагин «${plugin.name}» и его секреты?`)) return;
                try {
                    await pluginAdminRequest(`/api/plugins/${encodeURIComponent(plugin.id)}`, {
                        method: "DELETE",
                    });
                    setPluginStatus(`Плагин ${plugin.id} удалён.`);
                    await loadPlugins();
                } catch (error) {
                    setPluginStatus(error.message, true);
                }
            },
        ));

        const assignmentActions = document.createElement("div");
        assignmentActions.className = "plugin-actions";
        assignmentActions.appendChild(pluginButton(
            "Сохранить назначение",
            async () => {
                try {
                    await pluginAdminRequest(`/api/plugins/${encodeURIComponent(plugin.id)}`, {
                        method: "PUT",
                        body: JSON.stringify({
                            agents: Array.from(agentSelect.selectedOptions)
                                .map((option) => option.value),
                            enabled: plugin.enabled,
                        }),
                    });
                    setPluginStatus("Разрешения агентам обновлены.");
                    await loadPlugins();
                } catch (error) {
                    setPluginStatus(error.message, true);
                }
            },
        ));

        const secretInput = document.createElement("input");
        secretInput.type = "password";
        secretInput.autocomplete = "new-password";
        secretInput.placeholder = plugin.auth_type === "oauth2"
            ? "OAuth client secret (не показывается повторно)"
            : "API Key (не показывается повторно)";
        secretInput.className = "plugin-secret-input";
        if (plugin.auth_type === "none") {
            secretInput.hidden = true;
            actions.querySelector("button:nth-child(3)").hidden = true;
        }
        card.append(heading, description, authStatus);
        if (plugin.auth_type !== "none") card.appendChild(secretInput);
        card.append(assignment, assignmentActions, actions);
        list.appendChild(card);
    });
}

async function runPluginAction(plugin, action) {
    try {
        const data = await pluginAdminRequest(
            `/api/plugins/${encodeURIComponent(plugin.id)}/${action}`,
            { method: "POST" },
        );
        setPluginStatus(
            `${plugin.name}: ${data.message || (data.connected ? "подключён" : "операция выполнена")}`,
        );
        await loadPlugins();
    } catch (error) {
        setPluginStatus(error.message, true);
    }
}

document.getElementById("refresh-plugins").addEventListener("click", loadPlugins);
document.getElementById("refresh-plugin-logs").addEventListener("click", async () => {
    const list = document.getElementById("plugin-call-log");
    list.textContent = "Загрузка журнала...";
    try {
        const data = await pluginAdminRequest("/api/plugins/calls");
        list.innerHTML = "";
        if (!data.calls.length) {
            list.textContent = "Вызовов инструментов пока нет.";
            return;
        }
        data.calls.forEach((call) => {
            const item = document.createElement("li");
            item.className = `plugin-log-item ${call.status}`;
            const label = document.createElement("strong");
            label.textContent = `${call.created_at} · ${call.agent} · ${call.plugin_id}/${call.tool_name} · ${call.status}`;
            const details = document.createElement("pre");
            details.textContent = JSON.stringify({
                input: call.input,
                result: call.result,
            }, null, 2);
            item.append(label, details);
            list.appendChild(item);
        });
    } catch (error) {
        list.textContent = error.message || "Не удалось загрузить журнал.";
    }
});

function updatePluginFormFields() {
    const protocol = document.getElementById("plugin-protocol").value;
    document.getElementById("mcp-stdio-fields").hidden = protocol !== "mcp_stdio";
    document.getElementById("mcp-http-fields").hidden = protocol !== "mcp_http";
    document.getElementById("rest-fields").hidden = protocol !== "rest";
    const authType = document.getElementById("plugin-auth-type").value;
    document.getElementById("plugin-api-auth-fields").hidden = authType !== "api_key";
    document.getElementById("plugin-oauth-fields").hidden = authType !== "oauth2";
}

document.getElementById("plugin-protocol").addEventListener("change", updatePluginFormFields);
document.getElementById("plugin-auth-type").addEventListener("change", updatePluginFormFields);
document.getElementById("plugin-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const protocol = document.getElementById("plugin-protocol").value;
    const authType = document.getElementById("plugin-auth-type").value;
    const selectedAgents = Array.from(
        document.getElementById("plugin-agents").selectedOptions,
    ).map((option) => option.value);
    const config = {};
    let auth = {};
    try {
        if (protocol === "mcp_stdio") {
            config.command = document.getElementById("plugin-command").value.trim();
            config.args = JSON.parse(document.getElementById("plugin-args").value || "[]");
            config.api_key_env_var = document.getElementById("plugin-api-key-env").value.trim();
            config.tool_keywords = JSON.parse(
                document.getElementById("plugin-keywords").value || "{}",
            );
        } else if (protocol === "mcp_http") {
            config.endpoint = document.getElementById("plugin-mcp-endpoint").value.trim();
            config.tool_keywords = JSON.parse(
                document.getElementById("plugin-http-keywords").value || "{}",
            );
        } else {
            config.base_url = document.getElementById("plugin-rest-url").value.trim();
            config.health_path = document.getElementById("plugin-health-path").value.trim();
            config.tools = JSON.parse(
                document.getElementById("plugin-rest-tools").value || "[]",
            );
        }
        if (authType === "api_key") {
            auth = {
                header_name: document.getElementById("plugin-auth-header").value.trim(),
                prefix: document.getElementById("plugin-auth-prefix").value,
            };
        } else if (authType === "oauth2") {
            auth = {
                client_id: document.getElementById("plugin-oauth-client-id").value.trim(),
                authorization_url: document.getElementById("plugin-oauth-auth-url").value.trim(),
                token_url: document.getElementById("plugin-oauth-token-url").value.trim(),
                scopes: document.getElementById("plugin-oauth-scopes").value
                    .split(/\s+/).filter(Boolean),
            };
        }
    } catch (error) {
        setPluginStatus(`Проверьте JSON в конфигурации: ${error.message}`, true);
        return;
    }

    const button = document.getElementById("plugin-create-button");
    button.disabled = true;
    try {
        await pluginAdminRequest("/api/plugins", {
            method: "POST",
            body: JSON.stringify({
                id: document.getElementById("plugin-id").value.trim(),
                name: document.getElementById("plugin-name").value.trim(),
                description: document.getElementById("plugin-description").value.trim(),
                protocol,
                auth_type: authType,
                agents: selectedAgents,
                config,
                auth,
            }),
        });
        setPluginStatus("Плагин зарегистрирован. Подключение выполняется отдельно.");
        event.target.reset();
        document.getElementById("plugin-args").value = "[]";
        document.getElementById("plugin-keywords").value = "{}";
        document.getElementById("plugin-http-keywords").value = "{}";
        document.getElementById("plugin-rest-tools").value = "[]";
        populatePluginAgentOptions();
        updatePluginFormFields();
        await loadPlugins();
    } catch (error) {
        setPluginStatus(error.message, true);
    } finally {
        button.disabled = false;
    }
});

document.getElementById("plugin-admin-token").addEventListener("input", loadPlugins);
updatePluginFormFields();
populatePluginAgentOptions(["travel"]);

const oauthResult = new URLSearchParams(window.location.search).get("plugin_oauth");
if (oauthResult) {
    setPluginStatus(
        oauthResult === "connected"
            ? "OAuth-плагин подключён."
            : "OAuth-подключение не завершилось. Проверьте конфигурацию.",
        oauthResult !== "connected",
    );
    window.history.replaceState({}, "", window.location.pathname);
}

function populateFileAgents(agents) {
    const select = document.getElementById("file-agent");
    select.innerHTML = "";
    const allOption = document.createElement("option");
    allOption.value = "";
    allOption.textContent = "Доступно всем агентам";
    select.appendChild(allOption);
    agents.forEach((agent) => {
        const option = document.createElement("option");
        option.value = agent.name;
        option.textContent = agent.title;
        select.appendChild(option);
    });
}

function fileQueryUrl(path, extra = {}) {
    const params = new URLSearchParams({ user_id: browserUserId, ...extra });
    return `${path}?${params.toString()}`;
}

function fileSizeLabel(size) {
    if (size < 1024) return `${size} Б`;
    if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} КБ`;
    return `${(size / (1024 * 1024)).toFixed(1)} МБ`;
}

function renderChatFiles() {
    const list = document.getElementById("chat-file-list");
    list.replaceChildren();
    chatFiles.forEach((file) => {
        const chip = document.createElement("span");
        chip.className = "file-chip";
        const name = document.createElement("span");
        name.textContent = file.filename;
        const remove = document.createElement("button");
        remove.type = "button";
        remove.textContent = "×";
        remove.setAttribute("aria-label", `Убрать ${file.filename} из чата`);
        remove.addEventListener("click", async () => {
            try {
                const response = await fetch(
                    `/api/files/${encodeURIComponent(file.id)}/detach`,
                    {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({
                            user_id: browserUserId,
                            chat_id: browserChatId,
                        }),
                    },
                );
                const data = await response.json();
                if (!response.ok) throw new Error(data.detail || "Не удалось убрать файл");
                chatFiles = chatFiles.filter((item) => item.id !== file.id);
                renderChatFiles();
                loadFiles();
            } catch (error) {
                document.getElementById("chat-file-status").textContent =
                    error.message || "Не удалось убрать файл из чата.";
            }
        });
        chip.append(name, remove);
        list.appendChild(chip);
    });
}

async function loadChatFiles() {
    try {
        const response = await fetch(fileQueryUrl("/api/files", {
            chat_id: browserChatId,
        }));
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Не удалось загрузить вложения");
        chatFiles = data.files || [];
        renderChatFiles();
    } catch (error) {
        document.getElementById("chat-file-status").textContent =
            error.message || "Не удалось загрузить вложения чата.";
    }
}

document.getElementById("chat-file-picker-button").addEventListener("click", () => {
    document.getElementById("chat-file-input").click();
});

document.getElementById("chat-file-input").addEventListener("change", async (event) => {
    const selected = Array.from(event.target.files || []);
    if (!selected.length) return;
    const status = document.getElementById("chat-file-status");
    if (chatFiles.length + selected.length > 8) {
        status.textContent = "В чате можно использовать не более 8 файлов одновременно.";
        event.target.value = "";
        return;
    }
    const formData = new FormData();
    selected.forEach((file) => formData.append("files", file));
    formData.append("user_id", browserUserId);
    formData.append("chat_id", browserChatId);
    formData.append("purpose", document.getElementById("chat-file-purpose").value);
    formData.append(
        "allow_mem0",
        String(document.getElementById("chat-file-memory").checked),
    );
    formData.append("category", "chat");
    status.textContent = "Загрузка и проверка файлов...";
    try {
        const response = await fetch("/api/files", {
            method: "POST",
            body: formData,
        });
        const data = await response.json();
        if (!response.ok) {
            const detail = typeof data.detail === "string"
                ? data.detail
                : (
                    data.detail?.errors?.length
                        ? `${data.detail.message || "Не удалось загрузить файлы"} ${data.detail.errors.map((item) => `${item.filename}: ${item.error}`).join("; ")}`
                        : (data.detail?.message || "Не удалось загрузить файлы.")
                );
            throw new Error(detail);
        }
        const attachedFiles = [];
        for (const file of data.files || []) {
            const attachResponse = await fetch(
                `/api/files/${encodeURIComponent(file.id)}/attach`,
                {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        user_id: browserUserId,
                        chat_id: browserChatId,
                    }),
                },
            );
            const attachData = await attachResponse.json();
            if (!attachResponse.ok) {
                throw new Error(
                    attachData.detail || `Не удалось прикрепить ${file.filename}.`,
                );
            }
            attachedFiles.push(attachData.file);
        }
        chatFiles = [
            ...chatFiles,
            ...attachedFiles.filter(
                (file) => !chatFiles.some((existing) => existing.id === file.id),
            ),
        ];
        renderChatFiles();
        const issues = (data.errors || [])
            .map((item) => `${item.filename}: ${item.error}`)
            .concat((data.files || [])
                .filter((file) => file.knowledge_error)
                .map((file) => `${file.filename}: ${file.knowledge_error}`));
        status.textContent = issues.length
            ? `Загружено ${data.files.length}; ${issues.join("; ")}`
            : `Загружено файлов: ${data.files.length}.`;
        event.target.value = "";
        await loadFiles();
    } catch (error) {
        status.textContent = error.message || "Ошибка загрузки файлов.";
    } finally {
        event.target.value = "";
    }
});

async function loadFiles() {
    const list = document.getElementById("file-list");
    if (!list) return;
    list.textContent = "Загрузка файлов...";
    try {
        const query = document.getElementById("file-search").value.trim();
        const response = await fetch(fileQueryUrl("/api/files", query ? { query } : {}));
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Не удалось загрузить файлы");
        filesCache = data.files || [];
        renderFiles();
    } catch (error) {
        list.textContent = error.message || "Ошибка загрузки файлов.";
    }
}

function createFileAction(label, handler, className = "secondary-button") {
    const button = document.createElement("button");
    button.type = "button";
    button.className = className;
    button.textContent = label;
    button.addEventListener("click", handler);
    return button;
}

function renderFiles() {
    const list = document.getElementById("file-list");
    list.replaceChildren();
    if (!filesCache.length) {
        list.textContent = "Файлов пока нет. Загрузите их или прикрепите в чате.";
        return;
    }
    filesCache.forEach((file) => {
        const card = document.createElement("article");
        card.className = "file-card";
        const heading = document.createElement("div");
        heading.className = "file-card-heading";
        const title = document.createElement("div");
        const filename = document.createElement("strong");
        filename.textContent = file.filename;
        const meta = document.createElement("p");
        meta.className = "file-card-meta";
        const agent = file.agent_id
            ? ` · агент: ${file.agent_id}`
            : " · доступно агентам";
        meta.textContent = `${file.mime_type} · ${fileSizeLabel(file.size_bytes)} · ${file.category}${agent}`;
        title.append(filename, meta);
        const status = document.createElement("span");
        status.className = "plugin-badge";
        status.textContent = file.knowledge_indexed
            ? "В базе знаний"
            : (file.purpose === "chat" ? "Временное вложение" : "Сохранён");
        heading.append(title, status);

        const actions = document.createElement("div");
        actions.className = "file-actions";
        const preview = document.createElement("a");
        preview.className = "secondary-button";
        preview.textContent = "Просмотр";
        preview.href = fileQueryUrl(
            `/api/files/${encodeURIComponent(file.id)}/preview`,
        );
        preview.target = "_blank";
        preview.rel = "noopener noreferrer";
        const download = document.createElement("a");
        download.className = "secondary-button";
        download.textContent = "Скачать";
        download.href = fileQueryUrl(
            `/api/files/${encodeURIComponent(file.id)}/download`,
        );
        actions.append(preview, download);
        actions.appendChild(createFileAction("В текущий чат", async () => {
            try {
                const response = await fetch(
                    `/api/files/${encodeURIComponent(file.id)}/attach`,
                    {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({
                            user_id: browserUserId,
                            chat_id: browserChatId,
                        }),
                    },
                );
                const data = await response.json();
                if (!response.ok) throw new Error(data.detail || "Не удалось прикрепить файл");
                if (!chatFiles.some((item) => item.id === file.id)) {
                    chatFiles.push(data.file);
                    renderChatFiles();
                }
                document.getElementById("chat-file-status").textContent =
                    `${file.filename} добавлен в текущий чат.`;
                showPage("home");
            } catch (error) {
                document.getElementById("file-manager-status").textContent =
                    error.message || "Не удалось прикрепить файл.";
            }
        }));
        actions.appendChild(createFileAction("Анализировать", async () => {
            const panel = document.getElementById("file-analysis-panel");
            const output = document.getElementById("file-analysis-result");
            panel.hidden = false;
            output.textContent = `Анализируется ${file.filename}...`;
            try {
                const response = await fetch(
                    `/api/files/${encodeURIComponent(file.id)}/analyze`,
                    {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({
                            user_id: browserUserId,
                            save_facts_to_mem0: file.allow_mem0,
                        }),
                    },
                );
                const data = await response.json();
                if (!response.ok) throw new Error(data.detail || "Не удалось проанализировать файл");
                const savedFacts = data.saved_facts?.length
                    ? `\n\nСохранённые в Mem0 факты:\n${data.saved_facts.map(
                        (fact) => `• ${fact.key}: ${fact.value}`,
                    ).join("\n")}`
                    : "";
                output.textContent = `${data.analysis || ""}${savedFacts}`;
            } catch (error) {
                output.textContent = error.message || "Ошибка анализа файла.";
            }
        }));
        if (file.purpose !== "knowledge" || !file.knowledge_indexed) {
            actions.appendChild(createFileAction("В базу знаний", async () => {
                try {
                    const response = await fetch(
                        `/api/files/${encodeURIComponent(file.id)}/knowledge`,
                        {
                            method: "POST",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({
                                user_id: browserUserId,
                                agent_id: file.agent_id,
                            }),
                        },
                    );
                    const data = await response.json();
                    if (!response.ok) throw new Error(data.detail || "Не удалось добавить файл в базу знаний");
                    await loadFiles();
                } catch (error) {
                    document.getElementById("file-manager-status").textContent =
                        error.message || "Ошибка индексирования.";
                }
            }));
        }
        actions.appendChild(createFileAction("Удалить", async () => {
            if (!window.confirm(`Удалить «${file.filename}» и его индекс?`)) return;
            try {
                const response = await fetch(
                    fileQueryUrl(`/api/files/${encodeURIComponent(file.id)}`),
                    { method: "DELETE" },
                );
                const data = await response.json();
                if (!response.ok) throw new Error(data.detail || "Не удалось удалить файл");
                chatFiles = chatFiles.filter((item) => item.id !== file.id);
                renderChatFiles();
                await loadFiles();
            } catch (error) {
                document.getElementById("file-manager-status").textContent =
                    error.message || "Ошибка удаления файла.";
            }
        }, "danger-button"));
        card.append(heading, actions);
        list.appendChild(card);
    });
}

document.getElementById("file-manager-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const inputElement = document.getElementById("file-manager-input");
    const selected = Array.from(inputElement.files || []);
    const status = document.getElementById("file-manager-status");
    if (!selected.length) {
        status.textContent = "Выберите хотя бы один файл.";
        return;
    }
    const formData = new FormData();
    selected.forEach((file) => formData.append("files", file));
    formData.append("user_id", browserUserId);
    formData.append("purpose", document.getElementById("file-purpose").value);
    formData.append("category", document.getElementById("file-category").value || "general");
    formData.append("project_id", document.getElementById("file-project").value.trim());
    formData.append("agent_id", document.getElementById("file-agent").value);
    formData.append(
        "allow_mem0",
        String(document.getElementById("file-manager-memory").checked),
    );
    status.textContent = "Загрузка и обработка...";
    const button = document.getElementById("file-upload-button");
    button.disabled = true;
    try {
        const response = await fetch("/api/files", {
            method: "POST",
            body: formData,
        });
        const data = await response.json();
        if (!response.ok) {
            const detail = typeof data.detail === "string"
                ? data.detail
                : (data.detail?.message || "Не удалось загрузить файлы.");
            throw new Error(detail);
        }
        const issues = (data.errors || [])
            .map((item) => `${item.filename}: ${item.error}`)
            .concat((data.files || [])
                .filter((file) => file.knowledge_error)
                .map((file) => `${file.filename}: ${file.knowledge_error}`));
        status.textContent = issues.length
            ? `Загружено ${data.files.length}; ${issues.join("; ")}`
            : `Загружено файлов: ${data.files.length}.`;
        inputElement.value = "";
        await loadFiles();
    } catch (error) {
        status.textContent = error.message || "Ошибка загрузки файлов.";
    } finally {
        button.disabled = false;
    }
});

document.getElementById("file-search").addEventListener("input", () => {
    window.clearTimeout(window.fileSearchTimer);
    window.fileSearchTimer = window.setTimeout(loadFiles, 250);
});
document.getElementById("refresh-files").addEventListener("click", loadFiles);
document.getElementById("close-file-analysis").addEventListener("click", () => {
    document.getElementById("file-analysis-panel").hidden = true;
});

loadChatFiles();
loadFiles();

const cheburashkaButton = document.getElementById("cheburashka-button");
const cheburashkaSpeech = document.getElementById("cheburashka-speech");
const cheburashkaQuotes = [
    "Привет! Я Чебурашка — твой помощник 🐾",
    "Давай поставим новую задачу команде!",
    "Всё под контролем, работаем в потоке ✨",
    "Большие уши слышат любые идеи!",
];
let cheburashkaSpeechTimer;

cheburashkaButton?.addEventListener("click", () => {
    const quote = cheburashkaQuotes[
        Math.floor(Math.random() * cheburashkaQuotes.length)
    ];
    window.clearTimeout(cheburashkaSpeechTimer);
    cheburashkaSpeech.textContent = quote;
    cheburashkaSpeech.hidden = false;
    cheburashkaSpeechTimer = window.setTimeout(() => {
        cheburashkaSpeech.hidden = true;
    }, 3500);
});
