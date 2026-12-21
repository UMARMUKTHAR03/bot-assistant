// Read-only decision before showing protected workspace. Always recheck server-side, too.
export function accountNavigation(request, origin) {
  const path=origin==="https://oxygen-public-text-api.onrender.com"
    ? "/oxygen-account/_auth/profile" : "/api/staged-auth/profile";
  const common = {mode:"same-origin",credentials:"same-origin",redirect:"error",cache:"no-store"};
  const decide = async (response) => {
    if (response.status === 401) return {screen:"login"};
    if (!response.ok) throw new Error("Account setup is temporarily unavailable.");
    const data = await response.json();
    if (data.status === "needs_onboarding") return {screen:"name_and_birthday"};
    if (data.status === "ready" && typeof data.displayName === "string" && data.displayName.length > 0)
      return {screen:"workspace",displayName:data.displayName};
    throw new Error("Account setup status could not be confirmed.");
  };
  return {
    resume: async () => decide(await request(path,common)),
    completeFirstTime: async (displayName,birthday) => {
      const result=await decide(await request(path,{...common,method:"POST",
        headers:{"Content-Type":"application/json","X-Oxygen-Auth":"1"},
        body:JSON.stringify({displayName,birthday})}));
      return result.screen === "workspace" ? {...result,screen:"all_set"} : result;
    }
  };
}
