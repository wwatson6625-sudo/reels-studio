# One-time setup (about 20 minutes, done by you)

These steps need a human. Instagram and Meta don't allow bots to create accounts or apps.

## 1. Instagram account
1. Create a new account. Use the first available handle from: `physics.off`, `physicsoff.asmr`, `the.physics.off`.
2. Name: **Physics Off | Impossible ASMR**
3. Bio:
   ```
   where physics takes the day off 🫧
   impossible satisfying videos, daily
   🔊 sound on
   ```
4. Settings → Account type → **Switch to professional account** → **Creator**, category *Digital creator*.
5. Profile picture: Claude generates it with Higgsfield once your API key is connected.
6. Warm-up: before the first post, spend 10 minutes following and liking satisfying/ASMR accounts so the
   account looks human and is seeded into the right interest graph.

## 2. Higgsfield API key
1. Go to https://console.higgsfield.ai and sign in with your Higgsfield account.
2. Add funds. API usage is billed separately from your app subscription; start with $25–50.
   The pipeline caps spend at `daily_budget_usd` (default $15/day).
3. Create an API key. You get a **key ID** and a **secret**.
4. Give it to Claude through the secure form. Never paste it in chat.

## 3. Instagram API token (Instagram API with Instagram Login)
1. Go to https://developers.facebook.com, choose **My Apps → Create app**, and pick the **Business** type.
2. Add the **Instagram** product, then choose **API setup with Instagram login**.
3. Under **Generate access tokens**, add your new Instagram account and log in.
   Grant `instagram_business_basic`, `instagram_business_content_publish`, and `instagram_business_manage_insights`.
4. Copy the generated token (long-lived, valid 60 days) and the Instagram **user ID** shown beside it.
5. Give the token to Claude through the secure form. Paste the user ID into chat; it isn't secret.
   The app can stay in development mode, because you are posting to your own account.

## 4. GitHub repo (the studio's memory)
Create an empty **private** repo named `reels-studio` and tell Claude the `owner/name`.
Every run commits what it learned, so the next run starts smarter.
