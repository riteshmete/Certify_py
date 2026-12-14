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

// Ask the server, which asks Claude, where the name should go.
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
