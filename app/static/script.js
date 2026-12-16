const get = (id) => document.getElementById(id);

// Show the chosen template.
get("template").onchange = (event) => {
    const file = event.target.files[0];
    get("preview").hidden = get("detect").hidden = !file;
    get("dot").hidden = true;
    get("status").textContent = "";
    if (file) get("image").src = URL.createObjectURL(file);
};

// Put the name at (x, y) on the full-size image and mark it on the preview.
function place(x, y) {
    const image = get("image");
    get("nameX").value = x;
    get("nameY").value = y;
    get("dot").style.left = x * image.width / image.naturalWidth + "px";
    get("dot").style.top = y * image.height / image.naturalHeight + "px";
    get("dot").hidden = false;
}

get("image").onclick = (event) => {
    const image = event.target;
    place(
        Math.round(event.offsetX * image.naturalWidth / image.width),
        Math.round(event.offsetY * image.naturalHeight / image.height),
    );
};

// Ask the server, which asks Gemini, where the name should go.
get("detect").onclick = async () => {
    get("status").textContent = "Detecting...";
    const form = new FormData();
    form.append("template", get("template").files[0]);
    try {
        const response = await fetch("/detect", { method: "POST", body: form });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail);
        place(result.x, result.y);
        get("fontSize").value = result.font_size;
        get("status").textContent = "Done. Click the preview to adjust.";
    } catch (error) {
        get("status").textContent = error.message;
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
for (const id of ["image", "detect"]) get(id).addEventListener("click", formChanged);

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
