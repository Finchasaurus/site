async function loadProject() {
	const filename = window.projectFilename;

	if (!filename) return;

	const response = await fetch(`/projects/${filename}.json`);

	if (!response.ok) {
		throw new Error(`Could not load ${filename}.json`);
	}

	const config = await response.json();

	document.title = `Hoshiai.Space - ${config.title || filename}`;

	document.querySelector("header").textContent = config.header || config.title || filename;

	const bannerText = config.banner || config.title || filename;

	document.querySelector("scrolling-text").style.setProperty("--banner-text", `"${CSS.escape(bannerText)}"`);
}

loadProject();
