const form = document.querySelector("form");
const toggle = document.querySelector("#switch");
const submit = form.querySelector("button");
const errorBox = form.querySelector("[role=alert]");
let register = true;
toggle.onclick = () => {
    register = !register;
    document.querySelector("h1").textContent = register ? "Create your account" : "Welcome back";
    document.querySelector("#person").hidden = !register;
    form.elements.name.required = register;
    form.elements.password.autocomplete = register ? "new-password" : "current-password";
    submit.textContent = register ? "Create account" : "Log in";
    document.querySelector("footer span").textContent = register ? "Already have an account?" : "New to ChatTPG?";
    toggle.textContent = register ? "Log in" : "Create account";
    errorBox.textContent = "";
    form.elements[register ? "name" : "email"].focus();
};
form.onsubmit = async event => {
    event.preventDefault();
    submit.disabled = toggle.disabled = true;
    try {
        const response = await fetch(register ? "/auth/register" : "/auth/login", {
            method: "POST", mode:"same-origin", credentials:"same-origin", redirect:"error",
            referrerPolicy:"same-origin", referrer:location.origin+"/", headers: {"Content-Type":"application/json"},
            body: JSON.stringify(Object.fromEntries(new FormData(form)))
        });
        if (response.ok) {
            const params = new URLSearchParams(location.search);
            location.replace(params.get("thread") === "dot" ? "/?thread=dot" : params.get("view") === "new" ? "/?view=new" : "/");
        }
        else errorBox.textContent = (await response.json()).error;
    } catch {
        errorBox.textContent = "Could not reach ChatTPG. Check your connection and try again.";
    } finally {
        submit.disabled = toggle.disabled = false;
    }
};
const reveal = document.querySelector("#reveal");
function setVisible(visible) {
    form.elements.password.type = visible ? "text" : "password";
    reveal.setAttribute("aria-pressed",String(visible));
    reveal.title = visible ? "Hide password" : "Show password";
    reveal.setAttribute("aria-label", reveal.title);
}
reveal.onclick = () => setVisible(form.elements.password.type === "password");
toggle.addEventListener("click", () => setVisible(false));
reveal.innerHTML = '<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><path d="M2 12Q12 -3 22 12Q12 27 2 12Z"/><circle cx="12" cy="12" r="3.2"/><path class="slash" d="M4 4L20 20"/></svg>';
setVisible(false);
