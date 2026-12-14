async function loadProject() {
	const filename = window.projectFilename;

	if (!filename) return;

	const response = await fetch(`/projects/${filename}.json`);

	if (!response.ok) {
		throw new Error(`Could not load ${filename}.json`);
	}

	const config = await response.json();

	document.title = `Hoshiai.Space - ${config.title || filename}`;

	const bannerText = config.banner || config.title || filename;

	document.documentElement.style.setProperty("--banner-text", JSON.stringify(bannerText));
}

loadProject();
