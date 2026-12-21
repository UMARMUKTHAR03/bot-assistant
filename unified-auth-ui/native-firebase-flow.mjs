// Optional local pilot. No network or SDK initialization on import.
const controls = Object.freeze({ "Content-Type":"application/json", "X-Oxygen-Auth":"1" });
function validOrigin(expected, location) {
  if (typeof expected !== "string" || location?.origin !== expected) return false;
  try { const parsed = new URL(expected); return parsed.protocol === "https:" && parsed.origin === expected; }
  catch { return false; }
}
export function nativeFirebaseFlow({ enabled = false, expectedOrigin, auth, sdk, location, request }) {
  if (enabled !== true || !validOrigin(expectedOrigin, location) || !auth || !sdk || typeof request !== "function")
    return null;
  const submit = async (path, payload) => {
    const res = await request(path, {
      method:"POST", mode:"same-origin", credentials:"same-origin", redirect:"error",
      cache:"no-store", headers:controls, body:JSON.stringify(payload)
    });
    if (!res.ok || (await res.json())?.ok !== true) throw new Error("Could not confirm the Oxygen session.");
  };
  let busy = false;
  const run = async fn => {
    if (busy) throw new Error("Another account request is in progress.");
    busy = true;
    try { return await fn(); } finally { busy = false; }
  };
  return Object.freeze({
    login: (email, password) => run(async () => {
      let token;
      try {
        const { user } = await sdk.signInWithEmailAndPassword(auth, email, password);
        await sdk.reload(user);
        if (user.emailVerified !== true) return "verification_required";
        const result = await sdk.getIdTokenResult(user, true);
        if (result?.signInProvider !== "password" || typeof result?.token !== "string" ||
            !result.token.length || result.token.length > 8192) throw new Error("Email sign-in is unavailable.");
        token = result.token;
      } finally { await sdk.signOut(auth); }
      await submit("/auth/firebase/session", { idToken: token });
      location.replace("/");
      return "signed_in";
    }),
    logout: () => run(async () => {
      // Never redirect on a failed native logout; the user can retry from the current page.
      let clientCleared = true;
      try { await sdk.signOut(auth); } catch { clientCleared = false; }
      await submit("/auth/logout", {});
      if (!clientCleared) throw new Error("Could not confirm browser sign-out. Try again.");
      location.replace("/");
      return "signed_out";
    })
  });
}

// Reuse an existing sign-in form; do not create a registration page or add another provider.
export function mountNativeFirebaseForm({form,email,password,submit,status,flow}) {
  if (!flow || !form || !email || !password || !submit || !status) return false;
  status.setAttribute("role","status");
  let pending = false;
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (pending) return;
    const address = email.value.trim(), secret = password.value;
    if (!address || address.length > 254 || !secret || secret.length > 256 || email.validity?.valid === false) {
      status.textContent = "Check your email address and password.";
      return;
    }
    pending = true; submit.disabled = true; form.setAttribute("aria-busy","true");
    status.textContent = "Signing in…";
    try {
      const outcome = await flow.login(address,secret);
      if (outcome === "verification_required") status.textContent = "Verify your email, then try signing in again.";
    } catch {
      status.textContent = "Could not sign in. Check your details and try again.";
    } finally {
      password.value = ""; pending = false; submit.disabled = false; form.removeAttribute("aria-busy");
    }
  });
  return true;
}
