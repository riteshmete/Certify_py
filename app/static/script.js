const get = (id) => document.getElementById(id);

// Show the chosen template.
get("template").onchange = (event) => {
    const file = event.target.files[0];
    get("preview").hidden = !file;
    get("dot").hidden = true;
    if (file) get("image").src = URL.createObjectURL(file);
};

// Turn a click on the preview into coordinates on the full-size image.
get("image").onclick = (event) => {
    const { offsetX: x, offsetY: y, target: image } = event;
    get("nameX").value = Math.round(x * image.naturalWidth / image.width);
    get("nameY").value = Math.round(y * image.naturalHeight / image.height);
    get("dot").style.left = x + "px";
    get("dot").style.top = y + "px";
    get("dot").hidden = false;
};
