# DFS Website Navigator

A depth-first search (DFS) based website navigation tool that automatically explores websites, identifies UI elements, detects errors, and records all user interactions.

## Features

- **🔍 Automatic UI Element Detection**: Uses Google Gemini to identify clickable elements (buttons, links, menus) and input boxes
- **🌲 DFS Exploration**: Systematically explores the website using depth-first search algorithm
- **🚨 Error Detection**: Automatically detects and records errors on each page (404s, form validation errors, JS errors, etc.)
- **📝 Structured JSON Output**: Records all interactions and errors in a structured JSON format
- **📸 Screenshot Capture**: Saves screenshots of each unique state visited

## How It Works

```
                    ┌─────────────────┐
                    │   Start URL     │
                    └────────┬────────┘
                             │
                    ┌────────▼────────┐
                    │ Take Screenshot │
                    └────────┬────────┘
                             │
                    ┌────────▼────────┐
                    │ Gemini Analysis │
                    │ - Find elements │
                    │ - Check errors  │
                    └────────┬────────┘
                             │
              ┌──────────────┴──────────────┐
              │                             │
     ┌────────▼────────┐           ┌────────▼────────┐
     │ Element 1       │           │ Element 2       │
     │ (Click/Input)   │           │ (Click/Input)   │
     └────────┬────────┘           └────────┬────────┘
              │                             │
     ┌────────▼────────┐           ┌────────▼────────┐
     │ New Page State  │           │ New Page State  │
     │ (Recurse DFS)   │           │ (Recurse DFS)   │
     └────────┬────────┘           └────────┬────────┘
              │                             │
     ┌────────▼────────┐           ┌────────▼────────┐
     │ Go Back         │           │ Go Back         │
     └─────────────────┘           └─────────────────┘
```

## Usage

```bash
# Install dependencies
pip install -r requirements.txt

# Set up environment variables in .env:
# GOOGLE_CLOUD_PROJECT=your-project
# GOOGLE_APPLICATION_CREDENTIALS=path/to/credentials.json
# CUA_API_KEY=your-api-key
# CUA_SANDBOX_NAME=your-sandbox-name

# Run the navigator
python dfs_navigator.py
```

## Configuration

When running, you'll be prompted for:

1. **Website URL**: The starting URL to explore
2. **Max Depth**: How deep the DFS should go (default: 3)
3. **Max Actions Per Page**: Maximum elements to test on each page (default: 5)

## Output Structure

The tool generates:

### 1. `navigation_results.json`

```json
{
  "start_url": "https://example.com",
  "total_states_visited": 5,
  "total_actions_taken": 12,
  "errors_found": [
    {
      "state_id": "state_4",
      "error_description": "404 Page Not Found",
      "path_to_error": [
        {"action_type": "click", "target_element": {...}},
        {"action_type": "click", "target_element": {...}}
      ],
      "screenshot_path": "screenshots/state_4.png"
    }
  ],
  "all_states": {...}
}
```

### 2. `screenshots/` directory

Contains PNG screenshots of each unique page state visited.

## Error Detection

Gemini analyzes each screenshot to detect:

- HTTP errors (404, 500, etc.)
- Form validation errors
- JavaScript errors/exceptions
- UI error messages and alerts
- Broken layouts or missing content

## Gemini Analysis Prompts

The tool asks Gemini to identify:

1. **Clickable Elements**: buttons, links, menu items, tabs, checkboxes, dropdowns
2. **Input Elements**: text fields, email inputs, search boxes, textareas
3. **Errors**: Any visible error messages, alerts, or warning banners

## Data Classes

### `UIElement`
Represents an interactive element on the page:
- `element_id`: Unique identifier
- `element_type`: button, link, input, etc.
- `description`: What the element does
- `coordinates`: x, y pixel coordinates
- `input_value`: For input fields, the test value to enter

### `PageState`
Represents a unique page state:
- `state_id`: Unique state identifier
- `screenshot_hash`: MD5 hash for deduplication
- `elements`: List of UI elements found
- `has_error`: Whether an error was detected
- `error_description`: Description of any error

### `UserAction`
Represents an action taken:
- `action_type`: "click" or "input"
- `target_element`: The element interacted with
- `timestamp`: When the action occurred

## Tips for Best Results

1. **Start with smaller depth/actions** to understand the site structure
2. **Review screenshots** to verify Gemini's element detection
3. **Check error paths** - these show exactly how to reproduce each error
4. **Increase depth gradually** for thorough exploration

## Limitations

- Navigation is sequential (one action at a time)
- Some dynamic content may not be detected immediately
- Complex JavaScript interactions may require longer wait times
- Browser state (cookies, local storage) persists across the session
