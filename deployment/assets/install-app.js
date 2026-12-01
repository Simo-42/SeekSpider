(() => {
  "use strict";

  const bar = document.querySelector(".topbar-status");
  const installed = navigator.standalone ||
    window.matchMedia("(display-mode: standalone), (display-mode: window-controls-overlay)").matches;
  if (!bar || installed) return;

  const button = document.createElement("button");
  button.type = "button";
  button.className = "btn";
  button.id = "install-app-btn";
  button.textContent = "Installer l’app";
  button.setAttribute("aria-controls", "install-app-help");
  button.setAttribute("aria-expanded", "false");
  bar.append(button);

  const help = document.createElement("div");
  help.className = "install-app-help";
  help.id = "install-app-help";
  help.hidden = true;
  help.setAttribute("role", "region");
  help.setAttribute("aria-label", "Instructions d’installation");
  const instructions = document.createElement("p");
  const agent = navigator.userAgent;
  const appleMobile = /iPad|iPhone|iPod/.test(agent) || (/Macintosh/.test(agent) && navigator.maxTouchPoints > 1);
  if (appleMobile) {
    instructions.textContent = "Dans Safari, touchez Partager, puis Sur l’écran d’accueil. Activez Ouvrir comme app web si proposé, puis touchez Ajouter.";
  } else if (/Android/.test(agent)) {
    instructions.textContent = "Dans Chrome, ouvrez le menu ⋮ et choisissez Ajouter à l’écran d’accueil ou Installer l’application.";
  } else if (/Macintosh/.test(agent) && !/Chrome|Chromium|Edg|Firefox/.test(agent)) {
    instructions.textContent = "Dans Safari, ouvrez Partager, puis choisissez Ajouter au Dock.";
  } else {
    instructions.textContent = "Ouvrez ce lien dans Chrome ou Edge. Dans le menu du navigateur, cherchez Installer SeekSpider ou Installer cette page en tant qu’application.";
  }
  help.append(instructions);
  bar.closest(".topbar-inner").append(help);

  function showHelp(open) {
    help.hidden = !open;
    button.setAttribute("aria-expanded", String(open));
  }

  let installPrompt = null;
  window.addEventListener("beforeinstallprompt", event => {
    event.preventDefault();
    installPrompt = event;
  });
  window.addEventListener("appinstalled", () => {
    installPrompt = null;
    showHelp(false);
    button.hidden = true;
  });

  button.addEventListener("click", async () => {
    if (!installPrompt) {
      showHelp(help.hidden);
      return;
    }
    const prompt = installPrompt;
    installPrompt = null;
    button.disabled = true;
    showHelp(false);
    try {
      const result = await prompt.prompt();
      if ((result || await prompt.userChoice)?.outcome === "accepted") {
        button.hidden = true;
      }
    } catch {
      showHelp(true);
    } finally {
      button.disabled = false;
    }
  });

  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && !help.hidden) {
      showHelp(false);
      button.focus();
    }
  });
})();
