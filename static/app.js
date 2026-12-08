const titles = {
    home: "Главная",
    agents: "Агенты",
    memory: "Память",
    training: "Обучение",
    knowledge: "База знаний",
    history: "История",
    settings: "Настройки",
};

const navItems = document.querySelectorAll(".nav-item");
const pages = document.querySelectorAll(".page");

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

        const grid = document.getElementById("agent-grid");
        const pageGrid = document.getElementById("agents-page-grid");
        grid.innerHTML = "";
        pageGrid.innerHTML = "";

        data.agents.forEach((agent) => {
            grid.appendChild(createAgentCard(agent));
            pageGrid.appendChild(createAgentCard(agent));
        });
        document.getElementById("agent-count").textContent = data.agents.length;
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
            ? "Gemini подключён"
            : "Gemini требует ключ";
    } catch (error) {
        document.getElementById("health-status").textContent = "Система недоступна";
    }
}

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

    appendMessage("user", message);
    input.value = "";
    input.style.height = "auto";
    sendButton.disabled = true;

    try {
        const response = await fetch("/api/chat", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                message,
                user_id: "browser",
            }),
        });

        const data = await response.json();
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
    } catch (error) {
        appendMessage("assistant", error.message || "Произошла ошибка.");
    } finally {
        sendButton.disabled = false;
        input.focus();
    }
});

document.getElementById("clear-chat").addEventListener("click", () => {
    const messages = document.getElementById("messages");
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
