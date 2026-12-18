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
    document.querySelector("footer span").textContent = register ? "Already have an account?" : "New to Oxygen?";
    toggle.textContent = register ? "Log in" : "Create account";
    errorBox.textContent = "";
    form.elements[register ? "name" : "email"].focus();
};
form.onsubmit = async event => {
    event.preventDefault();
    submit.disabled = toggle.disabled = true;
    try {
        const response = await fetch(register ? "/auth/register" : "/auth/login", {
            method: "POST", headers: {"Content-Type":"application/json"},
            body: JSON.stringify(Object.fromEntries(new FormData(form)))
        });
        if (response.ok) location.replace("/");
        else errorBox.textContent = (await response.json()).error;
    } catch {
        errorBox.textContent = "Could not reach Oxygen. Check your connection and try again.";
    } finally {
        submit.disabled = toggle.disabled = false;
    }
};
const reveal = document.querySelector("#reveal");
function setVisible(visible) {
    form.elements.password.type = visible ? "text" : "password";
    reveal.setAttribute("aria-pressed",String(visible));
    reveal.textContent = visible ? "Hide password" : "Show password";
}
reveal.onclick = () => setVisible(form.elements.password.type === "password");
toggle.addEventListener("click", () => setVisible(false));
