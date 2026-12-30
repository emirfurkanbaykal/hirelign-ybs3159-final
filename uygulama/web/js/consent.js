// W1: the three consent boxes. The state lives outside the screen so a redraw does not clear it.
export const blankBoxes = () => ({ main: false, abroad: false, marketing: false });
export const setBox = (boxes, name, on) => ({ ...boxes, [name]: Boolean(on) });
// Only (a) and (b) are required; the marketing box (c) never opens the button.
export const canContinue = (boxes) => boxes.main && boxes.abroad;
export const acceptBoxes = (boxes) => ({ explicitConsent: boxes.main, abroadTransfer: boxes.abroad, marketingOptIn: boxes.marketing });

// The marketing choice and taking the consent back: the two switches of the profile.
export const setMarketing = (api, allow) => api.setMarketing(Boolean(allow));
export const WITHDRAW_CONFIRM_KEY = "withdrawConfirm";
export async function withdrawConsent(api, confirmed) {
  if (!confirmed()) return null;
  return api.withdrawConsent();
}
