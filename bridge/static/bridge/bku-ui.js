(function () {
  function openDialog(dialog) {
    if (!dialog) return;
    if (typeof dialog.showModal === "function") {
      if (!dialog.open) dialog.showModal();
    } else {
      dialog.setAttribute("open", "open");
    }
  }
  function closeDialog(dialog) {
    if (!dialog) return;
    if (typeof dialog.close === "function") {
      dialog.close();
    } else {
      dialog.removeAttribute("open");
    }
  }

  document.querySelectorAll("[data-open-dialog]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      openDialog(document.getElementById(btn.getAttribute("data-open-dialog")));
    });
  });

  document.querySelectorAll("dialog.modal").forEach(function (dialog) {
    dialog.querySelectorAll("[data-close-dialog]").forEach(function (btn) {
      btn.addEventListener("click", function () { closeDialog(dialog); });
    });
    dialog.addEventListener("click", function (ev) {
      if (ev.target === dialog) closeDialog(dialog);
    });
    if (dialog.getAttribute("data-auto-open") === "1") {
      openDialog(dialog);
    }
  });

  var preview = document.getElementById("transfer-preview");
  if (!preview) return;
  var jumlah = document.getElementById(preview.getAttribute("data-jumlah-id"));
  if (!jumlah) return;
  var bank = parseInt(preview.getAttribute("data-bank") || "0", 10) || 0;
  var tunai = parseInt(preview.getAttribute("data-tunai") || "0", 10) || 0;

  function rp(n) {
    try { return "Rp " + Number(n).toLocaleString("id-ID"); }
    catch (e) { return "Rp " + n; }
  }
  function update() {
    var v = parseInt(String(jumlah.value || "").replace(/[^0-9]/g, ""), 10) || 0;
    if (!v) {
      preview.innerHTML = "Masukkan nominal untuk melihat efek perpindahan saldo.";
      return;
    }
    preview.innerHTML =
      "<div class='tp-row'><span>Bank / Non Tunai</span><strong>" + rp(bank) + " → " + rp(bank - v) + "</strong></div>" +
      "<div class='tp-row'><span>Kas Tunai</span><strong>" + rp(tunai) + " → " + rp(tunai + v) + "</strong></div>" +
      "<div class='tp-row tp-total'><span>Total saldo</span><strong>" + rp(bank + tunai) + " (tetap)</strong></div>" +
      "<div class='tiny muted mt-4'>Pratinjau memakai saldo tersedia saat ini; validasi tanggal dan saldo tetap dilakukan sistem saat disimpan.</div>";
  }
  jumlah.addEventListener("input", update);
  update();
})();
