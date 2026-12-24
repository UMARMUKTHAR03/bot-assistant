// A revision binds each send to the provider the user actually selected in this tab.
(() => {
    window.providerHeaders = () => window.personalProvider
        ? {"X-Oxygen-Provider": window.personalProvider.revision} : {};
    window.syncSearch = () => {
        const api = window.personalProvider;
        document.querySelector("#research-indicator").hidden = api ? api.search === "off" : !profile?.onlineResearch;
    };
    window.setPersonalProvider = value => {
        if (window.personalProvider?.revision !== value?.revision) {
            window.closeSkydive?.();
            window.stopCallVideo?.();
        }
        window.personalProvider = value || null;
        window.syncSearch();
    };

    const choose = (title, pairs, selected) => {
        const label = prefNode("label", title);
        const select = prefNode("select");
        for (const [value, text] of pairs) select.add(new Option(text, value));
        if (selected) select.value = selected;
        label.append(select);
        return {label, select};
    };
    window.openProvider = async () => {
        if (!document.querySelector('#settings-form[data-local-personal-keys="true"]') || !window.account) {
            if (!window.account?.openRouterOAuth) return openSettingsDialog();
            if (activeCall || capture || pendingTextTurns.size) {
                prefDialog("Model & API").append(prefNode("p","Finish your call, recording or reply before switching models."));
                return;
            }
            const dlg=prefDialog("Model & API");
            const active=window.personalProvider?.provider==="openrouter";
            dlg.append(prefNode("p",active?"OpenRouter free text chat is connected. Each typed Send shares only the current message, not chat history, files, memory or instructions.":"Connect your own OpenRouter account for free text chat. Each typed Send shares only that message with OpenRouter and its routed model provider. No previous messages, files, saved memory, project instructions or evidence are shared. Replies lack previous context. No voice, images, web tools or paid fallback."));
            const info=prefNode("p","");
            const button=prefButton(active?"Disconnect":"Connect with OpenRouter",async()=>{
                button.disabled=true;
                try {
                    const route="/provider-auth/openrouter/"+(active?"disconnect":"start");
                    const result=await prefPost(route,{});
                    if(active) {
                        location.reload();
                    } else {
                        if(new URL(result.url).origin!=="https://openrouter.ai")throw Error();
                        location.assign(result.url);
                    }
                } catch {info.textContent="Connection could not be changed.";button.disabled=false;}
            });
            dlg.append(button,info);
            if(active)dlg.append(prefNode("p","Disconnect removes the key from this login. Revoke the app key in your OpenRouter account if you want to cancel the provider credential."));
            return;
        }
        if (activeCall || capture || pendingTextTurns.size) {
            const wait = prefDialog("Model & API");
            wait.append(prefNode("p","Finish your call, recording or reply before switching models."));
            return;
        }
        const dialog = prefDialog("Model & API");
        dialog.classList.add("api-panel");
        const content = prefNode("div");
        const info = prefNode("p", "Checking your connection…");
        info.setAttribute("role", "status");
        dialog.append(content, info);
        let pending, busy = false;
        const change = async data => {
            if (busy) return;
            busy = true;
            content.inert = true;
            info.textContent = data.action === "discover" ? "Getting your models…" : "Updating connection…";
            try {
                const result = await prefPost("/api/provider", data);
                if (result.pending) {
                    pending = result.pending;
                    if (dialog.open) showModels(pending);
                    else discard();
                    return;
                }
                pending = null;
                window.setPersonalProvider(result.personal);
                const settings = await request("/api/settings");
                window.refreshModel(settings);
                chatReady = Boolean(settings.modelStatus.ready);
                syncLockState();
                await setupMic();
                dialog.close();
                showTurnStatus(result.personal ? "Connected to " + result.personal.model : "Back to the host model.");
                if (document.querySelector("#full-settings-view:not([hidden])")) renderFullSettings("general");
            } catch (error) {
                info.textContent = error.message;
            } finally {
                busy = content.inert = false;
            }
        };
        const discard = () => {
            if (pending) prefPost("/api/provider", {action:"discard", revision:pending.revision}).catch(()=>{});
            pending = null;
        };
        dialog.addEventListener("close", discard);
        dialog.addEventListener("cancel", event => {if (busy) event.preventDefault();});
        const connect = () => {
            discard();
            info.textContent = "Use a restricted API key with a spending limit. Only connect on a host you trust.";
            const provider = choose("Provider", [["openai","OpenAI"], ["gemini","Google Gemini"]]);
            const label = prefNode("label","API key");
            const key = prefNode("input");
            Object.assign(key, {type:"password", autocomplete:"off", spellcheck:false, maxLength:512, placeholder:"Paste your API key"});
            key.setAttribute("autocapitalize","none");
            label.append(key);
            dialog.addEventListener("close", () => { key.value = ""; }, {once:true});
            const getModels = prefButton("Get models", () => {
                const value = key.value.trim();
                if (!value) {key.focus(); return;}
                key.value = "";
                change({action:"discover", provider:provider.select.value, key:value});
            }, "primary");
            key.onkeydown = e => { if (e.key === "Enter") getModels.click(); };
            content.replaceChildren(prefNode("p","Your key goes to this server and the selected provider to list models. The server holds it in memory for this login only, up to six hours after connecting. Sign out or disconnect to remove it."), provider.label, label, getModels);
        };
        const showModels = conn => {
            const model = choose(conn.provider === "openai" ? "OpenAI model" : "Gemini model",
                conn.models.map(id => [id,id]), conn.model);
            const search = choose("Web search", [["auto","Auto · current questions"],["always","Always"],["off","Off"]], conn.search);
            const speech = choose("Dictation & voice", [["","Host or device audio"],
                ...["alloy","ash","coral","echo","fable","nova","onyx","sage","shimmer"].map(name => [name,"OpenAI · " + name])], conn.speech);
            content.replaceChildren(model.label, search.label);
            if (conn.provider === "openai") content.append(speech.label,
                prefNode("small","OpenAI speech sends recordings for transcription and replies for AI voice playback. Both cost extra."));
            content.append(prefNode("p","The provider receives your messages, relevant history, instructions, memories and attached content. Model, search and audio charges apply. Some models may lack tool access."));
            const apply = prefButton(pending ? "Connect" : "Save changes", () =>
                change({action: pending ? "connect" : "update", model:model.select.value,
                    search:search.select.value, speech:speech.select.value, revision:conn.revision}), "primary");
            content.append(apply, prefButton("Use another key",connect));
            if (!pending) content.append(prefButton("Disconnect", () => change({action:"disconnect"})));
            info.textContent = pending ? "Select a model within five minutes." : "Connected for this login.";
        };
        try {
            const status = await request("/api/status");
            if (status.personal) showModels(status.personal);
            else connect();
        } catch (e) {info.textContent = e.message;}
    };
})();
