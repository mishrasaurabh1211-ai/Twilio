const screens = document.querySelectorAll(".card > section");
const statusMessage = document.querySelector("#status");
const profileForm = document.querySelector("#profile-form");
const preferencesForm = document.querySelector("#preferences-form");
const age = document.querySelector("#age");
const residence = document.querySelector("#residence");
const schemeUpdates = document.querySelector("#scheme-updates");
const deadlineReminders = document.querySelector("#deadline-reminders");
const preferredLanguage = document.querySelector("#preferred-language");
const confirmation = document.querySelector("#confirm-dialog");

const defaultPreferences = {
  schemeUpdates: false,
  deadlineReminders: false,
  sms_enabled: false,
  preferred_language: "en",
};

let profile = null;
let preferences = { ...defaultPreferences };
let removalMessage = "";

function showScreen(id, message = "") {
  for (const screen of screens) {
    screen.hidden = screen.id !== id;
  }

  document.getElementById(id).querySelector("h1").focus();
  statusMessage.textContent = message;
}

function showProfile(message) {
  document.querySelector("#saved-age").textContent = profile.age;
  document.querySelector("#saved-residence").textContent = profile.state;
  showScreen("profile", message);
}

function openProfileEditor() {
  profileForm.reset();
  residence.setCustomValidity("");
  document.querySelector("#editor-title").textContent = profile
    ? "Edit your profile"
    : "Create your profile";

  if (profile) {
    age.value = profile.age;
    residence.value = profile.state;
  }

  showScreen("profile-editor");
}

function confirmRemoval(title, description, message) {
  document.querySelector("#confirm-title").textContent = title;
  document.querySelector("#confirm-description").textContent = description;
  document.querySelector("#confirm-removal").textContent = title;
  removalMessage = message;
  confirmation.returnValue = "";
  confirmation.showModal();
}

document.querySelector("#agree").addEventListener("click", openProfileEditor);
document.querySelector("#edit-profile").addEventListener("click", openProfileEditor);

document.querySelector("#continue-as-guest").addEventListener("click", () => {
  showScreen("guest");
});

document.querySelector("#return-to-consent").addEventListener("click", () => {
  showScreen("consent");
});

document.querySelector("#cancel-edit").addEventListener("click", () => {
  showScreen(profile ? "profile" : "guest");
});

residence.addEventListener("input", () => {
  residence.setCustomValidity("");
});

profileForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const stateName = residence.value.trim();

  if (!stateName) {
    residence.setCustomValidity("Enter a state or union territory.");
    residence.reportValidity();
    return;
  }

  profile = { age: age.valueAsNumber, state: stateName };
  showProfile("Profile saved.");
});

document.querySelector("#open-preferences").addEventListener("click", () => {
  schemeUpdates.checked = preferences.schemeUpdates;
  deadlineReminders.checked = preferences.deadlineReminders;
  preferredLanguage.value = preferences.preferred_language;
  showScreen("preferences");
});

document.querySelector("#cancel-preferences").addEventListener("click", () => {
  showScreen("profile");
});

preferencesForm.addEventListener("submit", (event) => {
  event.preventDefault();
  preferences = {
    schemeUpdates: schemeUpdates.checked,
    deadlineReminders: deadlineReminders.checked,
    sms_enabled: schemeUpdates.checked || deadlineReminders.checked,
    preferred_language: preferredLanguage.value,
  };
  showProfile("SMS preferences saved.");
});

document.querySelector("#withdraw-consent").addEventListener("click", () => {
  confirmRemoval(
    "Withdraw consent",
    "This clears your saved details and turns off future SMS alerts. You can still continue as a guest.",
    "Consent withdrawn. Your saved details and SMS preferences were cleared.",
  );
});

document.querySelector("#delete-profile").addEventListener("click", () => {
  confirmRemoval(
    "Delete profile",
    "This deletes your saved profile and turns off future SMS alerts. You can still continue as a guest.",
    "Profile deleted. Future SMS alerts are off.",
  );
});

confirmation.addEventListener("close", () => {
  if (confirmation.returnValue !== "confirm") {
    return;
  }

  profile = null;
  preferences = { ...defaultPreferences };
  profileForm.reset();
  preferencesForm.reset();
  document.querySelector("#saved-age").textContent = "";
  document.querySelector("#saved-residence").textContent = "";
  showScreen("guest", removalMessage);
});