"use strict";
// Existing assets are carried forward, not certified for new distribution.
// Additional records require a specific app ID, upstream publisher source,
// and explicit support for the intended app-directory use and redistribution.
const oxygenPluginLogoRecords = Object.freeze([
  Object.freeze({id:"plugin_connector_1p_1a69035c238881919c4190932b2df699",path:"./assets/github-mark.svg",status:"existing",source:"https://brand.github.com/foundations/logo"}),
  Object.freeze({id:"plugin_connector_1p_ab21a553bfbc81919ea8fd1858e3ffa7",path:"./assets/google-drive.png",status:"existing",source:"https://developers.google.com/workspace/drive/api/guides/branding"}),
  Object.freeze({"id":"plugin_asdk_app_69d3e5ee6a708191baa733f7b8931995","path":"./assets/plugin-logos/supabase.svg","status":"verified","source":"https://supabase.com/brand-assets/supabase-icon-green-transparent.svg","rights":"https://supabase.com/brand","publisher":"https://supabase.com/blog/supabase-is-now-an-official-chatgpt-app","sha256":"eb9ffcd100ad26228a578100ba7cbfc5b383e4995338d122abdc6a3b4d210ed3"}),
  Object.freeze({"id":"plugin_asdk_app_699caef2d680819188727b0ddbb349dd","path":"./assets/plugin-logos/posthog.svg","status":"verified","source":"https://brand.posthog.com/logo/posthog-logomark-square.svg","rights":"https://brand.posthog.com/logo","publisher":"https://chatgpt.com/plugins/plugin_asdk_app_699caef2d680819188727b0ddbb349dd","sha256":"3b076454667f3ce18ccaa3de92f62ce8e7025da7748d9db2c92bf021385b483c"}),
  Object.freeze({"id":"plugin_asdk_app_69a089a326dc8191b32a3f2553f5be2c","path":"./assets/plugin-logos/linear.svg","status":"verified","source":"https://static.linear.app/design-assets/Linear-Brand-Assets.zip?v=3","rights":"https://linear.app/brand","publisher":"https://linear.app/integrations/chatgpt","sha256":"e683e95a5eb9b360ae06360c0350fd1b5fcf3d2222ef9de8e71fa0bc413dccc3"}),
  Object.freeze({"id":"plugin_asdk_app_69e0086d87088191a3edc052fa50c29f","path":"./assets/plugin-logos/neon.svg","status":"verified","source":"https://neon.com/brand/neon-brand-assets.zip","rights":"https://neon.com/brand","publisher":"https://openai.com/business/plugins/neon/","sha256":"a3cffcbca080539ada2c69e56cb1f019a4d4f0f516687cd1a9c11142715654cc"}),
  Object.freeze({"id":"plugin_asdk_app_691f1f8f72408191afdbbdf8242bdf86","path":"./assets/plugin-logos/netlify.svg","status":"verified","source":"https://www.netlify.com/assets/logos/netlify-logo-monogram.zip","rights":"https://www.netlify.com/about/#brand-assets","publisher":"https://chatgpt.com/plugins/plugin_asdk_app_691f1f8f72408191afdbbdf8242bdf86","sha256":"ad146aed149c194891d572fba8e711354053d102b2f625006f98fe2b076cc5b0"}),
  Object.freeze({"id":"plugin_asdk_app_6a5fadc929c081918a3bdc5543120088","path":"./assets/plugin-logos/cal-com.svg","status":"verified","source":"https://site.cal.com/landing/brand/cal-com-brand-assets.zip","rights":"https://site.cal.com/brand","publisher":"https://chatgpt.com/plugins/plugin_asdk_app_6a5fadc929c081918a3bdc5543120088","sha256":"32b037476bc096ebd999fd04a7d0757d397ef578b0439a73ba1880d8b811fcef"})
]);
const oxygenPluginLogos = new Map(oxygenPluginLogoRecords.filter(row =>
  /^\.\/assets\/(?:plugin-logos\/)?[a-z0-9-]+\.(?:png|webp|svg)$/.test(row.path) &&
  (row.status==="existing"||(row.status==="verified"&&typeof row.source==="string"&&typeof row.rights==="string"&&row.source.startsWith("https://")&&row.rights.startsWith("https://")))
).map(row=>[row.id,row]));
