# Finance for iPhone

A native SwiftUI app for your own Finance Tracker server. It needs iOS 17 or later and has no
third-party packages.

It has sign-in, a home summary, transactions (with splits and transfers), accounts (with card
statements and payments) and recurring payments. Budgets, bills, goals, analysis, receipt scanning,
voice, the copilot and notifications are only in the web app for now.

## Try it in the simulator

Open `Finance.xcodeproj` in Xcode, choose an iPhone simulator and press Run. A server on this Mac is
at `http://localhost:8000`.

## Put it on your iPhone

1. In Xcode, open **Settings → Apple Accounts** and add your Apple Account. A free one works.
2. Connect the iPhone with a cable, unlock it and tap **Trust**.
3. Select the **Finance** target, open **Signing & Capabilities** and choose your **Team**. If Xcode
   says the bundle identifier isn't available, change it to something of your own.
4. Choose your iPhone at the top of the window and press Run. The first time, turn on
   **Settings → Privacy & Security → Developer Mode** on the iPhone when asked.
5. If the iPhone doesn't trust the app, allow it in **Settings → General → VPN & Device Management**.
6. Enter your server's `https://` address in the app and sign in.

With a free Apple Account the app stops opening after 7 days; press Run again to renew it.

## Good to know

- The app needs your server for everything. It keeps no copy of your data on the phone.
- The sign-in is kept in the iPhone's Keychain, on that device only.
- Plain `http://` works only for addresses on your own network, and isn't encrypted.
