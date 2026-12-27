import { createApp } from "vue";
import App from "./App.vue";
import "./style.css";
import "./shell.css";
import "./content.css";
import "./mobile.css";

import { installControls } from "./ui";
createApp(App).use(installControls).mount("#app");
