# ============================================================
#  CWSRBS - Auto Deploy to GitHub via PowerShell
#  Run this in the same folder as your CWSRBS_App.zip
# ============================================================

Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  CWSRBS GitHub Deploy Script" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

# ── STEP 1: Check Git is installed ──────────────────────────
Write-Host "Checking Git is installed..." -ForegroundColor Yellow
try {
    $gitVersion = git --version 2>&1
    Write-Host "  ✅ Git found: $gitVersion" -ForegroundColor Green
} catch {
    Write-Host "  ❌ Git is not installed!" -ForegroundColor Red
    Write-Host "  Download from: https://git-scm.com/download/win" -ForegroundColor White
    Write-Host "  Install it, then run this script again." -ForegroundColor White
    Read-Host "Press Enter to exit"
    exit 1
}

# ── STEP 2: Ask for GitHub details ──────────────────────────
Write-Host ""
Write-Host "Enter your GitHub details:" -ForegroundColor Yellow
Write-Host "  (Find these in your browser URL when viewing your repo)" -ForegroundColor Gray
Write-Host "  Example URL: https://github.com/john123/cwsrbs" -ForegroundColor Gray
Write-Host ""

$githubUsername = Read-Host "  Your GitHub username"
$repoName       = Read-Host "  Your repository name (press Enter for 'cwsrbs')"
if ([string]::IsNullOrWhiteSpace($repoName)) { $repoName = "cwsrbs" }

$repoURL = "https://github.com/$githubUsername/$repoName.git"
Write-Host ""
Write-Host "  Repo URL will be: $repoURL" -ForegroundColor Cyan
Write-Host ""

# ── STEP 3: Find the zip file ───────────────────────────────
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if ([string]::IsNullOrWhiteSpace($scriptDir)) { $scriptDir = Get-Location }

$zipPath = Join-Path $scriptDir "CWSRBS_App.zip"

if (-not (Test-Path $zipPath)) {
    Write-Host "  ❌ Cannot find CWSRBS_App.zip in this folder:" -ForegroundColor Red
    Write-Host "     $scriptDir" -ForegroundColor White
    Write-Host ""
    Write-Host "  Make sure CWSRBS_App.zip and this script are in the same folder." -ForegroundColor Yellow
    Read-Host "Press Enter to exit"
    exit 1
}
Write-Host "✅ Found CWSRBS_App.zip" -ForegroundColor Green

# ── STEP 4: Extract zip ─────────────────────────────────────
$extractPath = Join-Path $scriptDir "cwsrbs_deploy"

Write-Host "Extracting zip..." -ForegroundColor Yellow
if (Test-Path $extractPath) {
    Remove-Item $extractPath -Recurse -Force
}
Expand-Archive -Path $zipPath -DestinationPath $extractPath -Force
Write-Host "  ✅ Extracted to: $extractPath" -ForegroundColor Green

# Find the inner cwsrbs folder
$projectPath = Join-Path $extractPath "cwsrbs"
if (-not (Test-Path $projectPath)) {
    # Maybe files are directly in extractPath
    $projectPath = $extractPath
}

# Verify app.py exists
if (-not (Test-Path (Join-Path $projectPath "app.py"))) {
    Write-Host "  ❌ Could not find app.py inside the zip." -ForegroundColor Red
    Read-Host "Press Enter to exit"
    exit 1
}
Write-Host "  ✅ Found app.py — project structure looks correct" -ForegroundColor Green

# ── STEP 5: Set up Git and push ─────────────────────────────
Write-Host ""
Write-Host "Setting up Git repository..." -ForegroundColor Yellow

Set-Location $projectPath

# Remove old .git if exists
if (Test-Path ".git") {
    Remove-Item ".git" -Recurse -Force
}

# Init git
git init
git branch -M main

# Set user info (needed for commit)
$gitEmail = git config --global user.email 2>&1
if ([string]::IsNullOrWhiteSpace($gitEmail)) {
    git config --global user.email "$githubUsername@users.noreply.github.com"
    git config --global user.name  "$githubUsername"
}

# Add remote
git remote add origin $repoURL

# Stage all files
git add .

# Show what will be committed
Write-Host ""
Write-Host "Files ready to upload:" -ForegroundColor Yellow
git status --short

Write-Host ""
git commit -m "Deploy CWSRBS - Co-Working Space Booking System"

# ── STEP 6: Push ────────────────────────────────────────────
Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  Pushing to GitHub..." -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "  A login window may pop up asking for your GitHub password." -ForegroundColor Yellow
Write-Host "  Use your GitHub username and a Personal Access Token (not your password)." -ForegroundColor Yellow
Write-Host ""
Write-Host "  To create a token: github.com > Settings > Developer settings" -ForegroundColor Gray
Write-Host "  > Personal access tokens > Tokens (classic) > Generate new token" -ForegroundColor Gray
Write-Host "  > Tick 'repo' checkbox > Generate > Copy the token" -ForegroundColor Gray
Write-Host ""

git push -u origin main --force

if ($LASTEXITCODE -eq 0) {
    Write-Host ""
    Write-Host "========================================" -ForegroundColor Green
    Write-Host "  ✅ SUCCESS! Code pushed to GitHub!" -ForegroundColor Green
    Write-Host "========================================" -ForegroundColor Green
    Write-Host ""
    Write-Host "  Your repo: https://github.com/$githubUsername/$repoName" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "  Next step: Go to your Render dashboard." -ForegroundColor White
    Write-Host "  Render will auto-redeploy in 1-2 minutes." -ForegroundColor White
    Write-Host "  Watch the Logs tab — when you see:" -ForegroundColor White
    Write-Host "    'Listening at http://0.0.0.0:10000'" -ForegroundColor Green
    Write-Host "  ...your site is live!" -ForegroundColor White
    Write-Host ""
} else {
    Write-Host ""
    Write-Host "  ❌ Push failed. Common fixes:" -ForegroundColor Red
    Write-Host ""
    Write-Host "  1. Wrong username or repo name — double-check spelling" -ForegroundColor Yellow
    Write-Host "  2. Used your password instead of a Personal Access Token" -ForegroundColor Yellow
    Write-Host "     Go to: github.com > Settings > Developer settings" -ForegroundColor Gray
    Write-Host "     > Personal access tokens > Generate new token (classic)" -ForegroundColor Gray
    Write-Host "     > Tick 'repo' > Generate > Copy token > use as password" -ForegroundColor Gray
    Write-Host "  3. Repo does not exist yet — create it on GitHub first" -ForegroundColor Yellow
    Write-Host "     (make sure it is PUBLIC and EMPTY)" -ForegroundColor Yellow
    Write-Host ""
}

Read-Host "Press Enter to close"
