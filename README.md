# Daily Story Video

Write your stories in one Excel file. Every day, one story becomes a video and arrives on your Telegram.

You set this up once. It takes a few accounts and some copying, and no coding.

**Cost:** you pay only Sarvam, for the voice. It is less than ₹2 for each minute of video (December 2026 price). The pictures and GitHub are free if you follow these steps.

---

## Part 1: Set up (only once)

### Step 1. Copy this project
1. Make a free account on [github.com](https://github.com/signup) and sign in.
2. On this page, press the green **Use this template** button, then **Create a new repository**.
3. Type any name, for example `my-stories`. Choose **Public**. Press **Create repository**.

You now have your own copy. **Do all the next steps in your own copy.**

> Public means anyone can open your project and read your stories. Do not write phone numbers, addresses or other private things in them. Your keys stay hidden, because they go in a different place (Step 5).

### Step 2. Make your Telegram bot
1. In Telegram, search for **@BotFather** and open it.
2. Send `/newbot`. Give it a name, then a username that ends in `bot`.
3. BotFather sends you a long **token**. Copy it and keep it safe.
4. Open your new bot, press **Start**, and send it `hi`. Do this on the same day as Step 6.

### Step 3. Get your Sarvam key (the voice)
1. Sign up at [dashboard.sarvam.ai](https://dashboard.sarvam.ai).
2. Open **API keys**, create a key and copy it.

### Step 4. Get your two Cloudflare keys (the pictures)
1. Make a free account at [dash.cloudflare.com](https://dash.cloudflare.com/sign-up).
2. Open the **Workers AI** page and choose **Use REST API**.
3. Press **Create a Workers AI API Token**, then **Create API Token**, then **Copy API Token**.
4. On the same page, copy the **Account ID** too.

Stay on Cloudflare's free plan. Then it cannot charge you.

### Step 5. Put your 4 keys in GitHub
In your copy, open **Settings → Secrets and variables → Actions** ([open it](../../settings/secrets/actions)). Press **New repository secret** and add these one by one. The names must be exactly the same.

| Name | Secret |
|---|---|
| `SARVAM_API_KEY` | your Sarvam key |
| `CLOUDFLARE_ACCOUNT_ID` | your Cloudflare Account ID |
| `CLOUDFLARE_API_TOKEN` | your Cloudflare token |
| `TELEGRAM_BOT_TOKEN` | the token from BotFather |

> **Never write a key in the Excel file or send it to anyone.** Anybody who has it can use your money.

---

## Part 2: Add your stories (whenever you like)

### Step 6. Fill in the Excel file and upload it
1. Click **stories.xlsx** in the file list above, then press the download button.
2. In the **Stories** tab, write one story for each day, in Hindi letters. You can add 5 days, 30 days or 300 days. The **Example** tab shows how.
3. In the **Settings** tab, click a yellow box to choose your picture style, video shape, video length, voice and daily time.
4. Save the file.
5. In your project, press **Add file → Upload files** ([open it](../../upload/main)). Drop the Excel file there and press **Commit changes**.

In a few minutes your bot sends you a sample of the voice and pictures, and tells you how many stories are ready. If something is wrong, it tells you which row to fix.

**That is all.** One video now comes every day, near the time you chose. It can be late on some days, because GitHub is sometimes slow to start.

---

## Common questions

**How do I add more days?** Write them in the same Excel file and upload it again. You can also start a new file from Day 1. Finished stories are not made twice.

**How long will my video be?** That depends on how much you write. About 800 letters make 1 minute, and 10 minutes is the most. The Excel file shows the minutes for each story.

**I want to change the style, voice or time.** Change it in the Settings tab and upload the file again.

**I want a video now.** Open [Actions → 2 - Make a video](../../actions/workflows/daily.yml), press **Run workflow**, then the green **Run workflow** button. This makes your next story.

**I want to make one day again.** Do the same, but type the day number first. You pay for the voice again.

**Nothing came on Telegram.**
1. Open your bot and send `hi` again.
2. Check that the 4 key names in Step 5 are exactly right.
3. Open [Actions](../../actions) and click the newest line with a red mark. The reason is written there.

**Check every video before you post it.** The voice can say a word wrongly, and a picture may not match the story. If you post it, tell YouTube or Instagram that it was made with AI.
