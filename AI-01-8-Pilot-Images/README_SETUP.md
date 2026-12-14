# AI-01.8 Pilot Image Downloader

This bundle contains a PowerShell downloader and the review template for the InfraPulse AI-01.8 pilot.

## Important

The current ChatGPT execution environment could verify the original Wikimedia Commons pages and licences, but it could not resolve/retrieve the `upload.wikimedia.org` image binaries. Therefore, this bundle does **not** pretend to contain the photographs. Run the script on your Windows machine (with internet access) to download the original image files and create `AI-01-8-Pilot-Images.zip` locally.

## Run on Windows

1. Extract this ZIP to a normal folder.
2. Open PowerShell in that extracted folder.
3. Run:

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\download_and_package.ps1
   ```

4. The script creates an `AI-01-8-Pilot-Images` folder and a ZIP with that name next to the script.

The script validates that each download is a JPEG and that it is within the InfraPulse 10 MiB evidence-upload limit. It also writes source/licence attribution into the image folder.

## Included candidates

- NIOSH trench-box photograph — public domain U.S. government work.
- MTA conduit installation photograph — CC BY 2.0.
- Potholes on road — CC BY-SA 4.0.
- Heavy machines for asphalt pavement — CC BY-SA 4.0.

The OCU Group case-study image mentioned in the earlier discussion is intentionally excluded because its reuse licence was not verified.

## Pilot caution

These are public reference photographs, not verified project acceptance evidence. They can support a small visual-screening demonstration, but they cannot prove hidden construction quality, dimensions, compaction, strength, or safety compliance. Record an independent human pre-assessment for each image before viewing any AI output. Do not send an image to Cloudflare until the external-processing approval gate in AI-01.8 has been satisfied.
