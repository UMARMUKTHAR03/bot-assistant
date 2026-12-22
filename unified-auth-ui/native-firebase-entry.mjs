// Bundle using the existing pinned Firebase Web dependency; no ambient SDK or network import.
import {initializeApp} from "firebase/app";
import * as sdk from "firebase/auth";
import {nativeFirebaseFlow} from "./native-firebase-flow.mjs";

export function createOxygenFirebaseBridge({enabled = false, expectedOrigin, publicConfig, verificationMail=false, signupEnabled=false, googleEnabled=false, appleEnabled=false, phoneEnabled=false} = {}) {
  if (enabled !== true || typeof expectedOrigin !== "string" || window.location.origin !== expectedOrigin ||
      !expectedOrigin.startsWith("https://")) return null;
  const {projectId, authDomain, apiKey, appId} = publicConfig || {};
  if (typeof projectId !== "string" || !/^[a-z][a-z0-9-]{4,28}[a-z0-9]$/.test(projectId) ||
      authDomain !== projectId+".firebaseapp.com" || typeof apiKey !== "string" ||
      !/^AIza[A-Za-z0-9_-]{20,80}$/.test(apiKey) || typeof appId !== "string" ||
      !/^1:[0-9]{4,20}:web:[0-9a-f]{10,64}$/.test(appId)) return null;
  const app = initializeApp({projectId, authDomain, apiKey, appId},"oxygen-native-pilot");
  const auth = sdk.initializeAuth(app, {persistence:sdk.inMemoryPersistence,...((googleEnabled===true||appleEnabled===true)&&signupEnabled===true?{popupRedirectResolver:sdk.browserPopupRedirectResolver}:{})});
  return nativeFirebaseFlow({enabled,expectedOrigin,auth,sdk,verificationMail,signupEnabled,googleEnabled,appleEnabled,phoneEnabled,location:window.location,
    request:window.fetch.bind(window)});
}
