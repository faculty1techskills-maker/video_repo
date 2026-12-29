#!/usr/bin/env bash
# Save the state folder back to the project, so tomorrow's run knows what is done.
set -e
git config user.name "daily-story-video"
git config user.email "daily-story-video@users.noreply.github.com"
git add state
if git diff --cached --quiet; then exit 0; fi
git commit -q -m "Save progress"
for try in 1 2 3 4 5; do
  if git pull -q --rebase origin "$GITHUB_REF_NAME" && git push -q origin "HEAD:$GITHUB_REF_NAME"; then exit 0; fi
  sleep $((try * 3))
done
echo "Could not save the progress"
exit 1
