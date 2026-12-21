// Dependencies are the modular Firebase Web SDK plus an Auth initialized with inMemoryPersistence.
// No provider config, credentials, real recipients, UI deployment, or side effects on module load.
const destinations = new Map([
  ["https://oxygen-chat-mic-private-preview.onrender.com", "/oxygen-app/"],
  ["https://oxygen-public-text-api.onrender.com", "/oxygen-account/login"]
]);
export function emailFlow(auth, sdk, location, request) {
  const origin = location.origin;
  if (!destinations.has(origin) || !auth || !sdk || typeof request !== "function")
    throw new Error("Private preview auth is unavailable.");
  const api = origin === "https://oxygen-public-text-api.onrender.com" ? "/oxygen-account/_auth/" : "/api/staged-auth/";
  const settings = {url: origin + destinations.get(origin), handleCodeInApp: false};
  const submit = async (route, body) => {
    const r = await request(api + route, {
      method: "POST", mode: "same-origin", credentials: "same-origin", redirect: "error",
      cache: "no-store", headers: {"Content-Type":"application/json", "X-Oxygen-Auth":"1"},
      body: JSON.stringify(body)
    });
    if (!r.ok) throw new Error("Could not confirm your session. Please try again.");
    const expected = route === "logout" ? "signed_out" : "authenticated";
    if ((await r.json()).status !== expected) throw new Error("Unexpected response from private preview.");
    return expected;
  };
  let busy = false;
  const act = async fn => {
    if (busy) throw new Error("Another account request is in progress.");
    busy = true;
    try { return await fn(); }
    finally { try { await sdk.signOut(auth); } finally { busy = false; } }
  };
  return {
    signup: (email, password) => act(async () => {
      const {user} = await sdk.createUserWithEmailAndPassword(auth, email, password);
      await sdk.sendEmailVerification(user, settings);
      // Never exchange credentials or open the workspace before email verification.
      return "check_email";
    }),
    login: (email, password) => act(async () => {
      const {user} = await sdk.signInWithEmailAndPassword(auth, email, password);
      await sdk.reload(user);
      if (!user.emailVerified) return "verification_required";
      return submit("session", {idToken: await sdk.getIdToken(user, true)});
    }),
    resendVerification: (email, password) => act(async () => {
      const {user} = await sdk.signInWithEmailAndPassword(auth, email, password);
      await sdk.reload(user);
      if (user.emailVerified) return "already_verified";
      await sdk.sendEmailVerification(user, settings);
      return "check_email";
    }),
    reset: (email) => act(async () => {
      try { await sdk.sendPasswordResetEmail(auth, email, settings); }
      catch (err) { if (err?.code !== "auth/user-not-found") throw err; }
      return "check_email_if_registered";
    }),
    logout: () => act(() => submit("logout", {}))
  };
}
