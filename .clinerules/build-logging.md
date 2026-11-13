# Automatic Build Logging Rule

After completing any task or step that creates, modifies, or deletes files in this workspace, you MUST append a new entry to `BUILD_LOG.md` in the project root directory (create `BUILD_LOG.md` if it does not exist yet).

Each entry MUST follow this exact format:

## [Step / Task Title]
- **User Prompt:** <Brief summary of what was requested>
- **Files Changed:** <List of files created, updated, or removed>
- **Summary:** <1-2 sentences explaining what the code does and how to verify it>
---