const get = (id) => document.getElementById(id);

// ---------- Design and live preview ----------

let template = null; // the template image, once it has loaded
let fonts = {}; // name: { name, url, cap_height }

const value = (id) => Number(get(id).value);

// The fonts come from the server, so the preview uses the same files as the certificates.
async function loadFonts() {
    const response = await fetch("/fonts");
    for (const font of (await response.json()).fonts) {
        fonts[font.name] = font;
        get("font").add(new Option(font.name));
        const face = new FontFace(font.name, `url(${font.url})`);
        document.fonts.add(face);
        face.load().then(draw);
    }
}
loadFonts();

get("template").onchange = async (event) => {
    const file = event.target.files[0];
    template = null;
    get("design").hidden = true;
    get("status").textContent = "";
    if (!file) return;
    const image = new Image();
    image.src = URL.createObjectURL(file);
    try {
        await image.decode();
    } catch {
        alert("This file isn't an image that can be used as a template.");
        return;
    }
    if (get("template").files[0] !== file) return; // another one was chosen meanwhile
    template = image;

    // Start with the name in the middle and the QR code in the bottom-right corner.
    const { naturalWidth: width, naturalHeight: height } = image;
    const setRange = (id, min, max, start) => Object.assign(get(id), { min, max, value: start });
    setRange("nameWidth", Math.round(width / 10), width, Math.round(width * 0.7));
    setRange("qrSize", 80, Math.max(Math.round(width * 0.4), 81), Math.max(Math.round(width / 8), 80));
    get("nameX").value = Math.round(width / 2);
    get("nameY").value = Math.round(height / 2);
    get("fontSize").value = Math.min(Math.max(Math.round(height / 15), 1), 200);
    get("qrX").value = Math.round(width * 0.96 - value("qrSize") / 2);
    get("qrY").value = Math.round(height * 0.94 - value("qrSize") * 0.57);
    get("design").hidden = false;
    draw();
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

// Preview the longest name, since that is the one that may not fit.
function sampleName() {
    const names = readPeople().map((person) => person.name).filter(Boolean);
    return names.reduce((longest, name) => name.length > longest.length ? name : longest, "") || "Aarav Sharma";
}

// Draw the certificate as the server will. Positions are in the template's own pixels.
function draw() {
    get("qrBox").hidden = !get("qrYes").checked;
    get("qrNote").textContent = get("qrYes").checked
        ? "Scanning the code shows that the certificate is genuine."
        : "Without them, nobody can check online that a certificate is genuine.";
    get("hint").textContent = get("qrYes").checked
        ? "Click or drag to place the name. Drag the QR code to move it."
        : "Click or drag to place the name.";
    const font = fonts[get("font").value];
    if (!template || !font) return;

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
        pen.strokeStyle = "#0071e3";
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

// Dragging the QR code moves it; anywhere else places the name.
get("preview").onpointerdown = (event) => {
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

get("design").addEventListener("input", draw);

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

// A new CSV means the checked people are out of date.
get("csv").onchange = () => {
    get("check").hidden = !get("csv").files[0];
    get("peopleBox").hidden = true;
    get("people").replaceChildren();
    draw();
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
        if (wrong) bad++;
    });
    get("peopleNote").textContent = `${people.length} people. ` + (
        !anyEmails ? "No emails found, so these certificates can't be emailed."
        : bad ? `${bad} with a missing or wrong email (in red) won't be emailed.`
        : "All emails look right.");
}

get("people").oninput = checkEmails;

get("addPerson").onclick = () => {
    addPerson("", "").focus();
    checkEmails();
    formChanged();
};

// Show the people who will get certificates. Generate uses whatever is in the table.
get("check").onclick = async () => {
    const file = get("csv").files[0];
    const form = new FormData();
    form.append("csv", file);
    get("check").disabled = true;
    get("check").textContent = "Checking...";
    try {
        const result = await (await post("/people", form)).json();
        if (get("csv").files[0] !== file) return; // another CSV was chosen meanwhile
        get("people").replaceChildren();
        for (const person of result.people) addPerson(person.name, person.email);
        checkEmails();
        get("peopleBox").hidden = false;
        formChanged();
    } catch (error) {
        alert(error.message);
    } finally {
        get("check").disabled = false;
        get("check").textContent = "Check names and emails";
    }
};

// ---------- Generate ----------

let batchId = null; // the certificates made last, which can be emailed
let sending = false;

// Emails carry the certificates as they were generated, so after a change they must be made again.
function formChanged() {
    if (!batchId || sending) return;
    batchId = null;
    showEmailStep();
    get("generateStatus").textContent = "You made changes. Generate again to email the certificates.";
}

get("makeForm").addEventListener("input", formChanged);

get("makeForm").onsubmit = async (event) => {
    event.preventDefault();
    const form = new FormData(get("makeForm"));
    if (!get("peopleBox").hidden) form.append("people", JSON.stringify(readPeople()));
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
        get("generateStatus").textContent = "Done. certificates.zip has been downloaded.";
        batchId = response.headers.get("X-Batch-ID");
        get("sendStatus").textContent = "";
        get("signInStatus").textContent = "";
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
    get("askForm").hidden = !canEmail || Boolean(account.email);
    get("emailForm").hidden = !canEmail || !account.email;
    get("sender").textContent = account.email || "";
}

async function loadAccount() {
    const response = await fetch("/auth/google/account");
    if (response.ok) account = await response.json();
    showEmailStep();
}

get("noEmail").onclick = () => { get("askForm").hidden = true; };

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
        for (const text of [person.name, person.email, person.status]) row.insertCell().textContent = text;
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
    }
};

async function followProgress() {
    while (true) {
        const status = await showStatus();
        const sent = status.people.filter((person) => person.status === "sent").length;
        const failed = status.people.filter((person) => person.status === "failed").length;
        get("sendStatus").textContent = `${sent} of ${sent + status.waiting} sent.`
            + (failed ? ` ${failed} failed.` : "")
            + (status.error ? ` ${status.error}` : "");
        if (!status.sending) return;
        await new Promise((done) => setTimeout(done, 1000));
    }
}
