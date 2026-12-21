"use strict";
// No API, model, saved account, or microphone integration in this static build.
panels.plans.cards=[
  ["Guest access","Explore the layout and try the chat controls. No account is required.","home"],
  ["What is included","The composer shows an informational demo message; no AI or search results are generated.","previewHelp"]
];
panels.help.cards[0]=["Try the composer","Type a sample, then press Send. This demo does not generate an AI reply.","home"];
panels.privacy.cards[0]=["Guest messages","Drafts and demo conversation text stay in this tab. Nothing is sent to an AI model or written to an account. New chat or refresh clears the conversation."];
panels.privacy.cards.push(["Web hosting","The host handles ordinary requests to load the site and its assets. It does not receive text entered into the composer."]);
panels.terms.intro="Explore this public design demo. It does not provide AI answers or advice.";
displaySample = ({search,article}) => {
  const message=search
    ? "Web search is off in this public demo. No lookup was made."
    : "Live Chat is off in this public demo. Your message stayed in this tab.";
  article.querySelector(".message-text").textContent=message;
  $("retry-sample").hidden=true;
  controls();
  say(message);
};
