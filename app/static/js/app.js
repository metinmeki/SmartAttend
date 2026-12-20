// Installable app (PWA)
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(function () {});

// Offline: stay on the page so photos and ticks are not lost
document.addEventListener("submit", function (e) {
  if (navigator.onLine === false) {
    e.preventDefault();
    alert("No internet connection. Nothing was lost — try again when you are back online.");
  }
});

// Going back on a phone can restore an old page with a disabled button: load it fresh
window.addEventListener("pageshow", function (e) { if (e.persisted) location.reload(); });

// Review page: tap anywhere on a student to tick/untick
function paintRow(box) {
  var row = box.closest("tr");
  row.classList.toggle("row-present", box.checked);
  row.classList.toggle("row-absent", !box.checked);
  var dot = row.querySelector(".dot");
  dot.classList.toggle("green", box.checked);
  dot.classList.toggle("orange", !box.checked);
}
document.querySelectorAll(".review-list input[name=present]").forEach(function (box) {
  box.addEventListener("change", function () { paintRow(box); });
  box.closest("tr").addEventListener("click", function (e) {
    if (e.target === box) return;
    box.checked = !box.checked;
    paintRow(box);
  });
});

// Class photo full screen (an installed app has no browser "back" button)
document.querySelectorAll("a[data-zoom]").forEach(function (link) {
  link.addEventListener("click", function (e) {
    e.preventDefault();
    var view = document.createElement("div");
    view.className = "zoom";
    var img = document.createElement("img");
    img.src = link.href;
    img.alt = "Classroom photo";
    var close = document.createElement("button");
    close.type = "button";
    close.className = "btn";
    close.textContent = "Close";
    close.addEventListener("click", function () { view.remove(); });
    view.appendChild(img);
    view.appendChild(close);
    document.body.appendChild(view);
    close.focus();
  });
});

// Confirm before dangerous form submits
document.querySelectorAll("form[data-confirm]").forEach(function (form) {
  form.addEventListener("submit", function (e) {
    if (!window.confirm(form.dataset.confirm)) e.preventDefault();
  });
});

// "All present" / "All absent" buttons on the review page
document.querySelectorAll("[data-check-all]").forEach(function (btn) {
  btn.addEventListener("click", function () {
    document.querySelectorAll('input[name="' + btn.dataset.checkAll + '"]').forEach(function (c) {
      c.checked = true;
      if (c.closest(".review-list")) paintRow(c);
    });
  });
});
document.querySelectorAll("[data-uncheck-all]").forEach(function (btn) {
  btn.addEventListener("click", function () {
    document.querySelectorAll('input[name="' + btn.dataset.uncheckAll + '"]').forEach(function (c) {
      c.checked = false;
      if (c.closest(".review-list")) paintRow(c);
    });
  });
});

// Show a spinner + loading label while recognition runs
document.querySelectorAll("button[data-loading]").forEach(function (btn) {
  btn.form && btn.form.addEventListener("submit", function (e) {
    if (e.submitter === btn) {
      setTimeout(function () {
        if (e.defaultPrevented) return;
        btn.disabled = true;
        btn.innerHTML = '<span class="btn-spinner"></span> ' + btn.dataset.loading;
      }, 0);
    }
  });
});

// Webcam capture: snapshots are added to the form's file input
document.querySelectorAll("[data-camera]").forEach(function (box) {
  var form = box.closest("form");
  var input = form.querySelector("[data-camera-target]");
  var video = box.querySelector("video");
  var startBtn = box.querySelector("[data-camera-start]");
  var snapBtn = box.querySelector("[data-camera-snap]");
  var thumbs = box.querySelector("[data-camera-thumbs]");
  var captured = new DataTransfer();
  var stream = null;

  // Keep files chosen from disk together with captured ones
  input.addEventListener("change", function () {
    var dt = new DataTransfer();
    Array.from(input.files).forEach(function (f) { if (!f.name.startsWith("camera_")) dt.items.add(f); });
    Array.from(captured.files).forEach(function (f) { dt.items.add(f); });
    input.files = dt.files;
  });

  // Submitting is blocked while a snapshot is still being saved, so it cannot get lost
  var pending = 0;
  form.addEventListener("submit", function (e) { if (pending) e.preventDefault(); });

  function removeFile(list, file) {
    var dt = new DataTransfer();
    Array.from(list).forEach(function (f) { if (f.name !== file.name) dt.items.add(f); });
    return dt;
  }

  startBtn.addEventListener("click", function () {
    if (stream) {
      stream.getTracks().forEach(function (t) { t.stop(); });
      stream = null; box.classList.remove("on"); snapBtn.disabled = true; startBtn.textContent = "Open camera";
      return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      alert("Camera not available. Open the site on http://localhost or https.");
      return;
    }
    navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 1920 }, height: { ideal: 1080 }, facingMode: "environment" } })
      .then(function (s) {
        stream = s; video.srcObject = s; box.classList.add("on");
        snapBtn.disabled = false; startBtn.textContent = "Close camera";
      })
      .catch(function (err) { alert("Could not open camera: " + err.message); });
  });

  snapBtn.addEventListener("click", function () {
    var canvas = document.createElement("canvas");
    canvas.width = video.videoWidth; canvas.height = video.videoHeight;
    canvas.getContext("2d").drawImage(video, 0, 0);
    pending++;
    canvas.toBlob(function (blob) {
      pending--;
      if (!blob) { alert("Could not take the photo. Wait for the camera picture and try again."); return; }
      var file = new File([blob], "camera_" + Date.now() + ".jpg", { type: "image/jpeg" });
      captured.items.add(file);
      var dt = new DataTransfer();
      Array.from(input.files).forEach(function (f) { dt.items.add(f); });
      dt.items.add(file);
      input.files = dt.files;

      var wrap = document.createElement("div");
      wrap.className = "thumb-wrap";
      var img = document.createElement("img");
      img.src = URL.createObjectURL(blob);
      img.alt = "Captured photo";
      wrap.appendChild(img);
      wrap.title = "Tap to remove";
      wrap.addEventListener("click", function () {
        captured = removeFile(captured.files, file);
        input.files = removeFile(input.files, file).files;
        wrap.remove();
      });
      thumbs.appendChild(wrap);

      var checkUrl = box.dataset.checkFaceUrl;
      if (checkUrl) {
        var badge = document.createElement("span");
        badge.className = "face-badge checking";
        badge.textContent = "…";
        wrap.appendChild(badge);
        var csrfMeta = document.querySelector("meta[name='csrf-token']");
        var fd = new FormData();
        fd.append("photo", file);
        if (csrfMeta) fd.append("_csrf", csrfMeta.content);
        fetch(checkUrl, { method: "POST", body: fd })
          .then(function (r) { return r.json(); })
          .then(function (data) {
            badge.textContent = data.ok ? "✓" : "✗";
            badge.className = "face-badge " + (data.ok ? "ok" : "fail");
            badge.title = data.ok
              ? "Face detected · quality " + Math.round((data.quality || 0) * 100) + "%"
              : data.msg;
          })
          .catch(function () { badge.remove(); });
      }
    }, "image/jpeg", 0.92);
  });
});
