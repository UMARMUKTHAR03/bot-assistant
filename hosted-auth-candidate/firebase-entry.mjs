// Bundle into the owner-gated page; do not serve unresolved npm imports to a browser.
import {initializeApp} from "firebase/app";
import * as sdk from "firebase/auth";
import {emailFlow} from "./email-flow.mjs";
export function createStagingEmailFlow(publicConfig) {
  if (!(window.location.origin === "https://oxygen-chat-mic-private-preview.onrender.com" ||
        window.location.origin === "https://oxygen-public-text-api.onrender.com") ||
      !publicConfig || typeof publicConfig.projectId !== "string" ||
      !/^[a-z][a-z0-9-]{4,28}[a-z0-9]$/.test(publicConfig.projectId) ||
      publicConfig.authDomain !== publicConfig.projectId + ".firebaseapp.com" ||
      !publicConfig.apiKey || !publicConfig.appId) throw new Error("Private preview auth is unavailable.");
  const {projectId, authDomain, apiKey, appId} = publicConfig;
  const app = initializeApp({projectId, authDomain, apiKey, appId}, "oxygen-staging");
  const auth = sdk.initializeAuth(app, {persistence: sdk.inMemoryPersistence});
  return emailFlow(auth, sdk, window.location, window.fetch.bind(window));
}
