const get = (id) => document.getElementById(id);

// ---------- Steps ----------

const steps = [...document.querySelectorAll(".step")];
const PEOPLE = 3, GENERATE = 4;
let openStep = 0;
let reached = 0; // the furthest step that can be opened

// Show one step at a time. The others shrink to one line that says what was chosen.
function showSteps() {
    const summaries = [
        template ? get("template").files[0].name : "",
        `${get("font").value}, ${get("fontSize").value}`,
        get("qrYes").checked ? "Yes" : "No",
        get("csv").files[0] ? get("people").rows.length + " people" : "",
        "",
    ];
    steps.forEach((step, i) => {
        const head = step.querySelector(".step-head");
        head.disabled = i > reached;
        head.setAttribute("aria-expanded", i === openStep);
        head.querySelector(".summary").textContent = i < reached ? summaries[i] : "";
        step.classList.toggle("done", i < reached && i !== openStep);
        step.querySelector(".step-body").hidden = i !== openStep;
    });
    steps[0].querySelector(".next").disabled = !template;
    steps[PEOPLE].querySelector(".next").disabled = !get("csv").files[0];
    showReady();
}

// Generating needs a template and a list of people that has been shown.
function showReady() {
    const count = get("people").rows.length;
    const ready = Boolean(template && count && !get("peopleBox").hidden && reached >= PEOPLE);
    const certificates = `${count} certificate${count === 1 ? "" : "s"}`;
    get("generate").disabled = !ready;
    if (ready) {
        get("readyNote").textContent = `${certificates} will be made with ${get("template").files[0].name} `
            + "and downloaded as certificates.zip.";
    }
    if (generated) return; // keep what it says about the last certificates
    get("generateStatus").textContent =
        ready ? `Ready to make ${certificates} in a ZIP file.`
        : template && get("csv").files[0] ? "Finish the steps above to generate certificates."
        : "Add a template and CSV to generate certificates.";
}

function goToStep(i) {
    openStep = i;
    reached = Math.max(reached, i);
    showSteps();
    steps[i].querySelector(".step-head").focus({ preventScroll: true });
    steps[i].scrollIntoView({ block: "nearest" });
}

async function nextStep() {
    if (steps[openStep].querySelector(".next").disabled) return;
    // Names must be looked at before certificates are made from them.
    if (openStep === PEOPLE && get("peopleBox").hidden) return checkPeople();
    goToStep(openStep + 1);
}

steps.forEach((step, i) => {
    step.querySelector(".step-head").onclick = () => goToStep(i);
    const next = step.querySelector(".next");
    if (next) next.onclick = nextStep;
});

// ---------- Design and live preview ----------

const START_HINT = "Use a blank certificate, without a name on it. Up to 10 MB and 2500 pixels wide or tall.";
const MAX_TEMPLATE_MB = 10, MAX_TEMPLATE_PIXELS = 2500; // the same as in app/core/limits.py
let template = null; // the template image, once it has loaded
let shownRow = null; // the person whose name is on the preview, if one was clicked
let fonts = {}; // name: { name, url, cap_height }

const value = (id) => Number(get(id).value);

// The fonts come from the server, so the preview uses the same files as the certificates.
async function loadFonts() {
    const response = await fetch("/fonts");
    for (const font of (await response.json()).fonts) {
        fonts[font.name] = font;
        const option = new Option(font.name);
        option.style.fontFamily = `"${font.name}"`;
        get("font").add(option);
        const face = new FontFace(font.name, `url(${font.url})`);
        document.fonts.add(face);
        face.load().then(draw);
    }
}
const fontsReady = loadFonts().catch(() => {}); // without fonts there is no preview

get("template").onchange = async (event) => {
    const file = event.target.files[0];
    template = null;
    generated = false;
    reached = openStep = 0;
    get("preview").hidden = true;
    get("emptyStage").hidden = false;
    get("hint").textContent = START_HINT;
    get("sampleLabel").textContent = "";
    get("templatePick").textContent = file ? "Replace" : "Browse";
    get("status").textContent = get("templateStatus").textContent = "";
    get("templateName").textContent = file ? file.name : "Choose a template image";
    get("templateInfo").textContent = "A blank certificate, PNG or JPG. Click or drop it here.";
    showSteps();
    if (!file) return;
    if (file.size > MAX_TEMPLATE_MB * 1024 * 1024) {
        get("templateStatus").textContent = `This image is too big. Use one of up to ${MAX_TEMPLATE_MB} MB.`;
        return;
    }
    const image = new Image();
    image.src = URL.createObjectURL(file);
    try {
        await image.decode();
        await fontsReady;
    } catch {
        get("templateStatus").textContent = "This file isn't an image that can be used as a template.";
        return;
    }
    if (get("template").files[0] !== file) return; // another one was chosen meanwhile
    if (Math.max(image.naturalWidth, image.naturalHeight) > MAX_TEMPLATE_PIXELS) {
        get("templateStatus").textContent = `This image is ${image.naturalWidth} × ${image.naturalHeight} pixels. `
            + `Make it smaller, up to ${MAX_TEMPLATE_PIXELS} pixels on its longest side.`;
        return;
    }
    template = image;

    const { naturalWidth: width, naturalHeight: height } = image;
    setStartingDesign();
    get("designNote").hidden = !restoreDesign();
    get("templateInfo").textContent = `${width} × ${height} pixels. Click or drop to replace it.`;
    get("preview").hidden = false;
    get("emptyStage").hidden = true;
    draw();
    showSteps();
};

// Start with the name in the middle and the QR code in the bottom-right corner.
function setStartingDesign() {
    const { naturalWidth: width, naturalHeight: height } = template;
    const setRange = (id, min, max, start) => Object.assign(get(id), { min, max, value: start });
    setRange("nameWidth", Math.round(width / 10), width, Math.round(width * 0.7));
    setRange("qrSize", 80, Math.max(Math.round(width * 0.4), 81), Math.max(Math.round(width / 8), 80));
    get("nameX").value = Math.round(width / 2);
    get("nameY").value = Math.round(height / 2);
    get("fontSize").value = Math.min(Math.max(Math.round(height / 15), 1), 200);
    get("qrX").value = Math.round(width * 0.96 - value("qrSize") / 2);
    get("qrY").value = Math.round(height * 0.94 - value("qrSize") * 0.57);
    get("font").selectedIndex = 0;
    get("color").value = "#000000";
    get("qrNo").checked = true;
}

// The last design is kept in this browser. Sizes and positions are kept as parts of the
// template's width or height, so they also fit a template of another size.
const DESIGN_KEY = "certify-design";
const WIDTHS = ["nameX", "nameWidth", "fontSize", "qrX", "qrSize"];
const HEIGHTS = ["nameY", "qrY"];

function saveDesign() {
    if (!template || [...WIDTHS, ...HEIGHTS].some((id) => !(value(id) > 0))) return; // a field is half typed
    const design = { font: get("font").value, color: get("color").value, qr: get("qrYes").checked };
    for (const id of WIDTHS) design[id] = value(id) / template.naturalWidth;
    for (const id of HEIGHTS) design[id] = value(id) / template.naturalHeight;
    try {
        localStorage.setItem(DESIGN_KEY, JSON.stringify(design));
    } catch { /* storage is turned off, so nothing is remembered */ }
}

function forgetDesign() {
    try {
        localStorage.removeItem(DESIGN_KEY);
    } catch { /* nothing was remembered */ }
}

// Use the last design, if there is one. Returns whether there was.
function restoreDesign() {
    let design;
    try {
        design = JSON.parse(localStorage.getItem(DESIGN_KEY));
    } catch { /* storage is turned off, or what it holds is damaged */ }
    if (!design || [...WIDTHS, ...HEIGHTS].some((id) => !(design[id] > 0))) return false;
    for (const id of WIDTHS) get(id).value = Math.max(Math.round(design[id] * template.naturalWidth), 1);
    for (const id of HEIGHTS) get(id).value = Math.max(Math.round(design[id] * template.naturalHeight), 1);
    get("fontSize").value = Math.min(value("fontSize"), 200);
    if (fonts[design.font]) get("font").value = design.font;
    get("color").value = design.color;
    get(design.qr ? "qrYes" : "qrNo").checked = true;
    return true;
}

get("resetDesign").onclick = () => {
    setStartingDesign();
    get("designNote").hidden = true;
    get("status").textContent = "";
    draw();
    formChanged();
    forgetDesign();
};

// The QR code's white box, kept on the template like the server does.
function qrBox() {
    const { naturalWidth: width, naturalHeight: height } = template;
    const size = Math.min(value("qrSize"), width, Math.floor(height / 1.14));
    const tall = Math.round(size * 1.14);
    return {
        size, tall,
        left: Math.min(Math.max(value("qrX") - size / 2, 0), width - size),
        top: Math.min(Math.max(value("qrY") - tall / 2, 0), height - tall),
    };
}

// Preview the person who was clicked, or the longest name, since that is the one that may not fit.
function sampleName() {
    const shown = shownRow?.isConnected && shownRow.querySelector("input").value.trim();
    if (shown) return shown;
    const names = readPeople().map((person) => person.name).filter(Boolean);
    return names.reduce((longest, name) => name.length > longest.length ? name : longest, "") || "Priya Patil";
}

// Draw the certificate as the server will. Positions are in the template's own pixels.
function draw() {
    get("qrBox").hidden = !get("qrYes").checked;
    get("qrNote").textContent = get("qrYes").checked
        ? "Scanning the code shows that the certificate is genuine."
        : "Without them, nobody can check online that a certificate is genuine.";
    get("font").style.fontFamily = `"${get("font").value}"`;
    get("colorCode").textContent = get("color").value.toUpperCase();
    if (!template) return;
    get("nameWidthLabel").textContent = Math.round(value("nameWidth") / template.naturalWidth * 100) + "%";
    get("qrSizeLabel").textContent = get("qrSize").value + " px";
    get("hint").textContent = get("qrYes").checked
        ? "Click or drag to place the name. Drag the QR code to move it."
        : "Click or drag to place the name.";
    const font = fonts[get("font").value];
    if (!font) return;

    const { naturalWidth: width, naturalHeight: height } = template;
    const canvas = get("preview");
    const scale = Math.min(1, 1400 / width); // big templates don't need a big preview
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    const pen = canvas.getContext("2d");
    pen.scale(scale, scale);
    pen.fillStyle = "black"; // shows through transparent areas, as on the certificates
    pen.fillRect(0, 0, width, height);
    pen.drawImage(template, 0, 0, width, height);

    // The name, made smaller if it is too wide.
    const x = value("nameX"), y = value("nameY"), name = sampleName();
    get("sampleLabel").textContent = `Sample recipient: ${name}`;
    const space = Math.min(value("nameWidth"), 2 * Math.min(x, width - x) * 0.95);
    let size = value("fontSize");
    const setFont = (family, pixels) => { pen.font = `${pixels}px "${family}"`; };
    pen.textRendering = "optimizeSpeed"; // spaces letters like the server
    pen.textAlign = "center";
    setFont(font.name, size);
    const wide = pen.measureText(name).width;
    if (wide > space) size = Math.max(Math.floor(size * space / wide), 1);
    setFont(font.name, size);
    pen.fillStyle = get("color").value;
    pen.fillText(name, x, y + font.cap_height * size / 2);

    // A dashed box shows the space for the name. It isn't on the certificates.
    if (space > 0) {
        const tall = value("fontSize") * 1.4;
        pen.strokeStyle = "#ff4d2e";
        pen.lineWidth = width / 500;
        pen.setLineDash([width / 100, width / 150]);
        pen.strokeRect(x - space / 2, y - tall / 2, space, tall);
    }

    if (get("qrYes").checked) {
        const { size: side, tall, left, top } = qrBox();
        pen.fillStyle = "white";
        pen.fillRect(left, top, side, tall);
        drawSampleQr(pen, left + side * 0.1, top + side * 0.1, side * 0.8);
        setFont("Lato", side * 0.1);
        pen.fillText("ID: 3F9A1C2B", left + side / 2, top + side * 1.04 + fonts.Lato.cap_height * side * 0.05);
    }
}

// Something that looks like a QR code. Each certificate gets its own real one.
function drawSampleQr(pen, left, top, side) {
    const cells = 25, cell = side / cells;
    pen.fillStyle = "black";
    const square = (column, row, count) =>
        pen.fillRect(left + column * cell, top + row * cell, count * cell, count * cell);
    for (let row = 0; row < cells; row++) {
        for (let column = 0; column < cells; column++) {
            const corner = (row < 8 && (column < 8 || column > 16)) || (row > 16 && column < 8);
            if (!corner && (row * 7 + column * 11 + row * column) % 5 < 2) square(column, row, 1);
        }
    }
    for (const [column, row] of [[0, 0], [18, 0], [0, 18]]) {
        square(column, row, 7);
        pen.fillStyle = "white";
        square(column + 1, row + 1, 5);
        pen.fillStyle = "black";
        square(column + 2, row + 2, 3);
    }
}

// ---------- Placing things on the preview ----------

let dragging = null; // which fields to move, and how far the pointer is from their position

function pointerPosition(event) {
    const box = get("preview").getBoundingClientRect();
    return {
        x: (event.clientX - box.left) * template.naturalWidth / box.width,
        y: (event.clientY - box.top) * template.naturalHeight / box.height,
    };
}

function movePlaced(event) {
    const { x, y } = pointerPosition(event);
    const inside = (number, max) => Math.round(Math.min(Math.max(number, 1), max - 1));
    get(dragging.x).value = inside(x + dragging.dx, template.naturalWidth);
    get(dragging.y).value = inside(y + dragging.dy, template.naturalHeight);
    draw();
    formChanged();
}

// Nothing on the preview can be changed while generating or emailing.
const canEdit = () => !get("makeForm").hidden && !get("makeForm").inert;

// Dragging the QR code moves it; anywhere else places the name.
get("preview").onpointerdown = (event) => {
    if (!canEdit()) return;
    const { x, y } = pointerPosition(event);
    dragging = { x: "nameX", y: "nameY", dx: 0, dy: 0 };
    if (get("qrYes").checked) {
        const { size, tall, left, top } = qrBox();
        if (x >= left && x <= left + size && y >= top && y <= top + tall) {
            dragging = { x: "qrX", y: "qrY", dx: left + size / 2 - x, dy: top + tall / 2 - y };
        }
    }
    get("preview").setPointerCapture(event.pointerId);
    movePlaced(event);
};
get("preview").onpointermove = (event) => { if (dragging) movePlaced(event); };
get("preview").onpointerup = get("preview").onpointercancel = () => { dragging = null; };

get("makeForm").addEventListener("input", draw);

for (const button of document.querySelectorAll(".pick-template")) {
    button.onclick = () => { if (canEdit()) get("template").click(); };
}

// A template can be dropped on the preview. Elsewhere, stop the browser from opening a dropped file.
const hasFile = (event) => event.dataTransfer.types.includes("Files");
const isFileField = (event) => event.target.type === "file";
addEventListener("dragover", (event) => {
    if (!hasFile(event) || isFileField(event)) return;
    event.preventDefault();
    const droppable = canEdit() && get("desk").contains(event.target);
    event.dataTransfer.dropEffect = droppable ? "copy" : "none";
    get("dropHere").hidden = !droppable;
});
addEventListener("dragleave", (event) => {
    if (!get("desk").contains(event.relatedTarget)) get("dropHere").hidden = true;
});
addEventListener("drop", (event) => {
    get("dropHere").hidden = true;
    if (!hasFile(event) || isFileField(event)) return;
    event.preventDefault();
    if (!canEdit() || !get("desk").contains(event.target)) return;
    const chosen = new DataTransfer(); // only the first file, if several were dropped
    chosen.items.add(event.dataTransfer.files[0]);
    get("template").files = chosen.files;
    for (const type of ["input", "change"]) get("template").dispatchEvent(new Event(type, { bubbles: true }));
});

// Ask the server, which asks Gemini, where the name should go and how it should look.
get("detect").onclick = async () => {
    const file = get("template").files[0];
    const form = new FormData();
    form.append("template", file);
    get("detect").disabled = true;
    get("status").textContent = "Looking at your template...";
    try {
        const result = await (await post("/detect", form)).json();
        if (get("template").files[0] !== file) return; // another template was chosen meanwhile
        get("nameX").value = result.x;
        get("nameY").value = result.y;
        get("fontSize").value = result.font_size;
        get("nameWidth").value = result.name_width;
        get("font").value = result.font;
        get("color").value = result.color;
        draw();
        formChanged();
        get("status").textContent = `Suggested: ${result.font}, size ${result.font_size}. Change anything you like.`;
    } catch (error) {
        get("status").textContent = error.message;
    } finally {
        get("detect").disabled = false;
    }
};

// Send a form to the server. Errors become messages the page can show.
async function post(url, form) {
    const response = await fetch(url, { method: "POST", body: form });
    if (!response.ok) {
        const result = await response.json().catch(() => ({}));
        throw new Error(typeof result.detail === "string" ? result.detail : "Something went wrong. Check the form and try again.");
    }
    return response;
}

// ---------- Names and emails ----------

// A new CSV replaces the people in the table.
get("csv").onchange = () => {
    generated = false;
    get("csvPick").textContent = get("csv").files[0] ? "Replace" : "Browse";
    get("csvHelp").hidden = Boolean(get("csv").files[0]);
    get("csvName").textContent = get("csv").files[0]?.name ?? "Choose a CSV file";
    get("checkStatus").textContent = "";
    get("peopleBox").hidden = true;
    get("people").replaceChildren();
    reached = Math.min(reached, PEOPLE);
    draw();
    showSteps();
    if (get("csv").files[0]) checkPeople();
};

function addPerson(name, email) {
    const row = get("people").insertRow();
    const nameInput = document.createElement("input");
    nameInput.value = name;
    nameInput.ariaLabel = "Name";
    const emailInput = document.createElement("input");
    emailInput.value = email;
    emailInput.ariaLabel = "Email";
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "remove";
    remove.textContent = "×";
    remove.ariaLabel = "Remove person";
    remove.onclick = () => { row.remove(); checkEmails(); formChanged(); };
    for (const element of [nameInput, emailInput, remove]) row.insertCell().append(element);
    return nameInput;
}

function readPeople() {
    return [...get("people").rows].map((row) => {
        const [name, email] = row.querySelectorAll("input");
        return { name: name.value.trim(), email: email.value.trim() };
    });
}

// Highlight missing and wrong emails, unless the CSV has no emails at all.
function checkEmails() {
    draw(); // the longest name may have changed
    const valid = /^[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$/;
    const people = readPeople();
    const anyEmails = people.some((person) => person.email);
    let bad = 0;
    people.forEach((person, i) => {
        const wrong = anyEmails && !valid.test(person.email);
        get("people").rows[i].querySelectorAll("input")[1].classList.toggle("wrong", wrong);
        get("people").rows[i].classList.toggle("bad", wrong);
        if (wrong) bad++;
    });
    get("peopleNote").textContent = `${people.length} people. ` + (
        !anyEmails ? "No emails found, so these certificates can't be emailed."
        : bad ? `${bad} with a missing or wrong email (in red) won't be emailed.`
        : "All emails look right.");
    showReady();
}

get("people").oninput = checkEmails;

// Clicking or tabbing to a person shows their name on the preview.
get("people").addEventListener("focusin", (event) => {
    if (!event.target.matches("input")) return;
    shownRow?.classList.remove("shown");
    shownRow = event.target.closest("tr");
    shownRow.classList.add("shown");
    draw();
});

get("addPerson").onclick = () => {
    addPerson("", "").focus();
    checkEmails();
    formChanged();
};

// Show the people who will get certificates. Generate uses whatever is in the table.
async function checkPeople() {
    const file = get("csv").files[0];
    const form = new FormData();
    form.append("csv", file);
    steps[PEOPLE].querySelector(".next").disabled = true;
    get("checkStatus").textContent = "Checking names and emails...";
    try {
        const result = await (await post("/people", form)).json();
        if (get("csv").files[0] !== file) return; // another CSV was chosen meanwhile
        get("people").replaceChildren();
        for (const person of result.people) addPerson(person.name, person.email);
        get("peopleBox").hidden = false;
        get("checkStatus").textContent = "";
        checkEmails();
        formChanged();
    } catch (error) {
        if (get("csv").files[0] === file) get("checkStatus").textContent = error.message;
    } finally {
        if (get("csv").files[0] === file) showSteps();
    }
}

// ---------- Generate ----------

let batchId = null; // the certificates made last, which can be emailed
let generated = false; // whether certificates were made from this template and CSV
let sending = false;
let emailing = false; // whether the email part is open instead of the steps

// Emails carry the certificates as they were generated, so after a change they must be made again.
function formChanged() {
    saveDesign();
    if (!batchId || sending) return;
    batchId = null;
    showEmailStep();
    get("generateStatus").textContent = "You made changes. Generate again to email the certificates.";
}

get("makeForm").addEventListener("input", formChanged);

get("makeForm").onsubmit = (event) => event.preventDefault();

get("generate").onclick = async () => {
    goToStep(GENERATE);
    const form = new FormData(get("makeForm"));
    form.append("people", JSON.stringify(readPeople()));
    batchId = null;
    showEmailStep();
    get("makeForm").inert = true; // no changes while generating
    get("generateStatus").textContent = "Generating...";
    try {
        const response = await post("/save", form);
        const link = document.createElement("a");
        link.href = URL.createObjectURL(await response.blob());
        link.download = "certificates.zip";
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 60000);
        generated = true;
        get("generateStatus").textContent = "Done. certificates.zip has been downloaded.";
        batchId = response.headers.get("X-Batch-ID");
        get("sendStatus").textContent = "";
        get("signInStatus").textContent = "";
        get("progress").hidden = true;
        emailing = true;
        await showStatus();
        await loadAccount();
    } catch (error) {
        get("generateStatus").textContent = error.message;
    } finally {
        get("makeForm").inert = false;
    }
};

// ---------- Google sign-in ----------

let account = { set_up: false, email: null }; // the Gmail the emails are sent from

// Show the question, or the email form once signed in. Show neither if nobody can be emailed.
function showEmailStep() {
    const canEmail = batchId && account.set_up
        && lastStatus.people.some((person) => person.status !== "no valid email");
    const open = Boolean(canEmail && emailing);
    get("makeForm").hidden = open;
    get("askForm").hidden = !open || Boolean(account.email);
    get("emailForm").hidden = !open || !account.email;
    get("emailAgain").hidden = !canEmail;
    // The preview can't be changed while emailing. These keep their space, so it doesn't jump.
    for (const id of ["hint", "pickTemplate"]) get(id).style.visibility = open ? "hidden" : "";
    get("preview").classList.toggle("locked", open);
    get("sender").textContent = account.email || "";
}

async function loadAccount() {
    const response = await fetch("/auth/google/account");
    if (response.ok) account = await response.json();
    showEmailStep();
}

function setEmailing(open) {
    emailing = open;
    showEmailStep();
}
const backButtons = document.querySelectorAll(".back");
for (const button of [get("noEmail"), ...backButtons]) button.onclick = () => setEmailing(false);
get("emailAgain").onclick = () => setEmailing(true);

// Signing in happens in a popup, so this page keeps the template, table and certificates.
get("signIn").onclick = () => {
    const popup = window.open("/auth/google/login", "certify-google", "width=500,height=650");
    get("signInStatus").textContent = popup
        ? "Finish signing in in the Google window."
        : "Your browser blocked the sign-in window. Allow popups for this site and try again.";
};

// The popup says when it is done.
new BroadcastChannel("certify-google").onmessage = () => {
    get("signInStatus").textContent = "";
    if (!sending) loadAccount();
};

get("signOut").onclick = async () => {
    get("signOut").disabled = true;
    try {
        await post("/auth/google/logout");
        await loadAccount();
    } catch (error) {
        get("sendStatus").textContent = error.message;
    } finally {
        get("signOut").disabled = false;
    }
};

// If Google ended the sign-in, go back to the question and say why.
async function checkSignedIn(message) {
    await loadAccount();
    if (!account.email) get("signInStatus").textContent = message;
}

// ---------- Email ----------

let lastStatus = null;

// Get the batch's progress from the server and show it.
async function showStatus() {
    const response = await fetch(`/batches/${batchId}`);
    const status = await response.json();
    if (!response.ok) throw new Error(status.detail);
    lastStatus = status;

    get("recipients").replaceChildren();
    for (const person of status.people) {
        const row = get("recipients").insertRow();
        for (const text of [person.name, person.email, person.status || "waiting"]) row.insertCell().textContent = text;
        row.classList.toggle("bad", ["failed", "no valid email"].includes(person.status));
    }
    get("localWarning").hidden = !status.local_links;

    const failed = status.people.filter((person) => person.status === "failed").length;
    const { waiting } = status;
    get("send").textContent =
        status.sending ? "Sending..."
        : !waiting ? "Nobody left to email"
        : failed ? `Retry: send to ${waiting} remaining`
        : `Send to ${waiting} ${waiting === 1 ? "person" : "people"}`;
    get("send").disabled = status.sending || !waiting;
    return status;
}

get("draft").onclick = async () => {
    const event = get("event").value.trim();
    if (!event) {
        get("draftStatus").textContent = "Enter the event name first.";
        return;
    }
    if (get("message").value.trim() && !confirm("Replace the current subject and message?")) return;
    const form = new FormData();
    form.append("event", event);
    form.append("tone", get("tone").value);
    get("draft").disabled = true;
    get("draftStatus").textContent = "Writing...";
    try {
        const result = await (await post("/draft", form)).json();
        get("subject").value = result.subject;
        get("message").value = result.message;
        get("draftStatus").textContent = result.ai
            ? "Read it and change anything you like before sending."
            : "The AI isn't available, so here is a plain message. Change anything you like.";
    } catch (error) {
        get("draftStatus").textContent = error.message;
    } finally {
        get("draft").disabled = false;
    }
};

get("test").onclick = async () => {
    get("test").disabled = true;
    get("sendStatus").textContent = "Sending a test...";
    try {
        const form = new FormData(get("emailForm"));
        const result = await (await post(`/batches/${batchId}/test`, form)).json();
        get("sendStatus").textContent = `Test sent to ${result.sent_to}. Check that inbox before sending to everyone.`;
    } catch (error) {
        get("sendStatus").textContent = error.message;
        await checkSignedIn(error.message);
    } finally {
        get("test").disabled = false;
    }
};

get("emailForm").onsubmit = async (event) => {
    event.preventDefault();
    if (sending || !lastStatus.waiting) return;
    const count = lastStatus.waiting;
    if (!confirm(`Email ${count} ${count === 1 ? "person" : "people"} now? This can't be undone.`)) return;

    sending = true;
    get("makeForm").inert = get("test").disabled = get("send").disabled = get("signOut").disabled = true;
    for (const button of backButtons) button.disabled = true;
    try {
        await post(`/batches/${batchId}/send`, new FormData(get("emailForm")));
        await followProgress();
        if (lastStatus.error) await checkSignedIn(get("sendStatus").textContent);
    } catch (error) {
        get("sendStatus").textContent = error.message;
        get("send").disabled = false;
        await checkSignedIn(error.message);
    } finally {
        sending = false;
        get("makeForm").inert = get("test").disabled = get("signOut").disabled = false;
        for (const button of backButtons) button.disabled = false;
    }
};

async function followProgress() {
    while (true) {
        const status = await showStatus();
        const sent = status.people.filter((person) => person.status === "sent").length;
        const failed = status.people.filter((person) => person.status === "failed").length;
        Object.assign(get("progress"), { hidden: false, max: sent + status.waiting, value: sent });
        get("sendStatus").textContent = `${sent} of ${sent + status.waiting} sent.`
            + (failed ? ` ${failed} failed.` : "")
            + (status.error ? ` ${status.error}` : "");
        if (!status.sending) return;
        await new Promise((done) => setTimeout(done, 1000));
    }
}

get("hint").textContent = START_HINT;
draw();
showSteps();
