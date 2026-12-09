# File storage and analysis

The shared `FileManager` stores original files on disk and metadata in SQLite.
It uses the existing ChromaDB knowledge base only after a user explicitly
chooses to index a file. File contents are not automatically written to Mem0.

## Supported formats

- Documents: PDF, DOCX, TXT, MD, CSV, XLSX, PPTX
- Images: PNG, JPG/JPEG, GIF, WEBP, BMP, TIF/TIFF
- Video: MP4/M4V, MOV, WEBM, MKV, AVI

Text is extracted locally from documents and tables. Images, PDF pages, office
document images, and video frames/audio can be passed to the configured Gemini
model when the user asks an agent to use or analyze them. Video processing
extracts up to six frames from the first 90 seconds and up to 90 seconds of
mono audio. Scanned PDFs rely on model-based visual reading; OCR is not run
during ordinary uploads. Model-based analysis and visual indexing use the
configured Gemini API and may consume its quota; ordinary upload and local text
extraction do not make those model calls.

## Limits and retention

- Maximum upload size: 20 MiB per file by default.
- Maximum stored data: 500 MiB per user by default.
- Maximum files in one chat request: 8.
- Temporary chat attachments expire after 24 hours and are removed on the next
  file operation or application start.

Override the size and storage defaults with `FILE_MAX_SIZE_MB`,
`FILE_MAX_STORAGE_MB`, and `FILE_STORAGE_ROOT`.

## Storage choices and privacy

Choose **current chat** for a temporary attachment, **My Files** to keep an
original, or **Knowledge Base** to explicitly extract/index searchable content
in the existing ChromaDB. A file can be assigned to one agent. Mem0 receives
only facts from an explicit analysis action when the user enabled that file's
Mem0 consent; file contents and ordinary file-based chat messages are not saved
to Mem0.

File access is owner-scoped using the supplied user ID. This application does
not yet authenticate that ID, so the current check is not sufficient for a
public multi-user deployment. Put the API behind trusted authentication and
derive the user ID server-side before exposing it beyond a trusted environment.
