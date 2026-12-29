// Client-side image preview & size check (server also strictly validates)
document.addEventListener("DOMContentLoaded", () => {
  const fileInput = document.querySelector('input[type="file"][data-preview]');
  if (!fileInput) return;

  const previewImg = document.getElementById(fileInput.dataset.preview);
  const errorBox = document.getElementById("upload-client-error");

  fileInput.addEventListener("change", () => {
    if (errorBox) errorBox.textContent = "";
    const file = fileInput.files && fileInput.files[0];
    if (!file) {
      if (previewImg) previewImg.style.display = "none";
      return;
    }

    const maxBytes = 5 * 1024 * 1024;
    if (file.size > maxBytes) {
      if (errorBox) errorBox.textContent = "File exceeds 5 MB limit.";
      fileInput.value = "";
      if (previewImg) previewImg.style.display = "none";
      return;
    }

    if (previewImg && file.type.startsWith("image/")) {
      const reader = new FileReader();
      reader.onload = (e) => {
        previewImg.src = e.target.result;
        previewImg.style.display = "block";
      };
      reader.readAsDataURL(file);
    }
  });
});
