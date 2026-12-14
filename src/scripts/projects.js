const list = document.getElementById("post-list");
const template = document.getElementById("project-template");

const files = window.projectFiles ?? [];

const projects = files.filter((file) => !file.isDirectory && file.name.endsWith(".md") && !file.name.startsWith("_"));

function decodePreview(preview) {
	if (!preview) return "";

	try {
		return new TextDecoder().decode(Uint8Array.from(atob(preview), (c) => c.charCodeAt(0)));
	} catch {
		return "";
	}
}

function getDescription(markdown) {
	markdown = markdown.replace(/^---[\s\S]*?---\s*/, "");

	const paragraphs = markdown.replace(/```[\s\S]*?```/g, "").split(/\r?\n\s*\r?\n/);

	for (const paragraph of paragraphs) {
		const clean = paragraph
			.replace(/^#+\s*/gm, "")
			.replace(/!\[.*?\]\(.*?\)/g, "")
			.replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
			.replace(/[\*_\`~>#]/g, "")
			.replace(/<[^>]*>/g, "")
			.replace(/\s+/g, " ")
			.trim();

		if (clean.length > 20) {
			return clean.length > 150 ? clean.slice(0, 147) + "..." : clean;
		}
	}

	return "A cool project boyo";
}

function getFallbackTitle(filename) {
	return filename.replace(/[-_]/g, " ").replace(/\b\w/g, (char) => char.toUpperCase());
}

async function getProjectConfig(filename) {
	const configFile = files.find((item) => item.name === `${filename}.json`);

	if (!configFile) return {};

	try {
		const response = await fetch(`/projects/${filename}.json`);

		if (response.ok) {
			return await response.json();
		}
	} catch (error) {
		console.warn(`Could not load ${filename}.json`, error);
	}

	return {};
}

function sortProjects(projects) {
	return projects.sort((a, b) => {
		const dateA = Date.parse(a.config.date) || 0;
		const dateB = Date.parse(b.config.date) || 0;

		return dateB - dateA;
	});
}

function createProjectElement(file, filename, config) {
	const clone = template.content.cloneNode(true);

	const article = clone.querySelector(".project");
	const link = clone.querySelector("a");
	const title = clone.querySelector("h2");
	const description = clone.querySelector(".blurb");
	const thumbnail = clone.querySelector(".thumbnail");

	title.textContent = config.title ?? getFallbackTitle(filename);

	description.textContent = config.description ?? getDescription(decodePreview(file.preview));

	link.href = `/projects/${filename}.html`;

	thumbnail.loading = "lazy";
	thumbnail.decoding = "async";
	thumbnail.src = config.thumbnail ? config.thumbnail : `/projects/${filename}.png`;
	thumbnail.alt = `${title.textContent} thumbnail`;

	thumbnail.onerror = () => {
		thumbnail.onerror = null;
		thumbnail.src = "/images/project-placeholder.png";
		thumbnail.alt = "Project placeholder";
	};

	if (Array.isArray(config.tags)) {
		article.classList.add(...config.tags);
	}

	return clone;
}

async function loadProjects() {
	if (projects.length === 0) {
		list.append("Aint nothing here");
		return;
	}

	const loadedProjects = projects.map((file) => {
		const filename = file.name.replace(/\.md$/i, "");
		const config = {};

		const element = createProjectElement(file, filename, config);

		list.appendChild(element);

		return {
			file,
			filename,
			config,
			element: list.lastElementChild,
		};
	});

	await Promise.all(
		loadedProjects.map(async (project) => {
			project.config = await getProjectConfig(project.filename);

			const config = project.config;
			const article = project.element;

			if (!article) return;

			const title = article.querySelector("h2");
			const description = article.querySelector(".blurb");
			const thumbnail = article.querySelector(".thumbnail");

			title.textContent = config.title ?? getFallbackTitle(project.filename);

			description.textContent = config.description ?? getDescription(decodePreview(project.file.preview));

			if (config.thumbnail) {
				thumbnail.src = config.thumbnail;
			}

			if (Array.isArray(config.tags)) {
				article.classList.add(...config.tags);
			}
		}),
	);

	sortProjects(loadedProjects);

	const fragment = document.createDocumentFragment();

	for (const project of loadedProjects) {
		fragment.appendChild(project.element);
	}

	list.replaceChildren(fragment);
}

loadProjects();
