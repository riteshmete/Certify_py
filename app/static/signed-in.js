// Runs in the sign-in popup: tells the main page, then closes the popup.
new BroadcastChannel("certify-google").postMessage("signed in");
setTimeout(() => window.close(), 500);
