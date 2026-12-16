import { mount } from "svelte";
import "@fontsource/poppins/latin-400.css";
import "@fontsource/poppins/latin-ext-400.css";
import "@fontsource/poppins/latin-500.css";
import "@fontsource/poppins/latin-ext-500.css";
import "@fontsource/poppins/latin-600.css";
import "@fontsource/poppins/latin-ext-600.css";
import "./app.css";
import App from "./App.svelte";
import { initTheme, settings } from "./lib/settings.svelte";

initTheme();
document.documentElement.lang = settings.lang;
mount(App, { target: document.getElementById("app")! });
