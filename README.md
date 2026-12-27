# ArthkoshTracker

**A Local-First Personal Finance & Family Budget Management Application**

ArthkoshTracker is a personal and family finance management application built with Python, Streamlit, and SQLite. It helps individuals and families track daily expenses, monitor investments, manage budgets, and maintain an overview of their financial health.

The application combines expense tracking, interactive dashboards, investment portfolios, budgeting templates, and a customizable scratchpad into a single, easy-to-use interface.

All financial records are maintained in local SQLite database files, allowing users to manage separate personal, family, or financial-year profiles.

👉 [View extended documentation: (includes additional details; some topics may overlap with this README)](https://dghorai.github.io/arthkosh-tracker/)

---

## ✨ Key Features

### 1. Expense Management
* Editable SQLite-backed expense ledger.
* Add, edit, and delete expense records.
* Primary-category management through the sidebar.
* Category-based filtering.
* Summary popover displaying:
  * Total expenditure.
  * Number of entries.
  * Average expenditure.
  * Category-wise spending share.

### 2. Dashboard & Analytics
* Date-range-based expense filtering.
* Overall expenditure summary in Indian Rupees (`₹`).
* Uniform category summary cards with icons.
* Interactive Altair pie chart.
* Daily spending trend visualization.
* Category-wise spending analysis.

### 3. Portfolio Summary
Three snapshot-based portfolio views:
* **Financial Status:** Overview of the overall financial position.
* **Yearly Status:** Historical investment trends with Plotly/Matplotlib visualizations and cumulative calculations.
* **Current-Year Investments:** Summary of investments made during the current financial year.

### 4. Investments Portfolio
Dedicated investment tracking sections:

| Investment Category | Description |
| :--- | :--- |
| **PPF** | Public Provident Fund |
| **SSY** | Sukanya Samriddhi Yojana |
| **NPS** | National Pension System |
| **Custom Categories** | Add as many investment categories as you need |

Additional capabilities:
* Multiple account tables per investment category.
* Custom investment categories.
* Add and delete investment records.
* Yearly investment status tracking.
* Monthly investment breakdowns for supported instruments.

### 5. Budgeting Template
A five-tab financial planning module:
* **Budgeting**
* **Follow Up**
* **Needed / Maintain**
* **Subscriptions**
* **EMIs & Work**

Features include:
* Savings / Needs / Wants categorization.
* Shared category synchronization.
* Budget planning and expense follow-up.
* Subscription management.
* Automatic next-recharge calculations.
* Automatic yearly-cost calculations.
* EMI and recurring payment tracking.

### 6. Eclectic Grid
A customizable 15-column scratchpad (`C1`–`C15`).

Features include:
* Inline cell editing.
* Sticky row numbers.
* Keyboard arrow-key navigation.
* Range-based conditional cell coloring.
* Row addition and deletion.
* Automatic color shifting after row operations.
* Numeric column totals.
* SQLite-based data persistence.

---

## 🖥️ Application Architecture & Workflow

ArthkoshTracker follows a simple startup-to-dashboard workflow.

The application first asks the user to select an existing SQLite database or create a new one. Once a database is activated, the main application interface loads with a fixed top navigation bar.

### 1. Application Workflow

```
+-----------------------------------------------------------------------------+
|  STARTUP SCREEN (when active_db_path is not set)                            |
|                                                                             |
|  🏺🪙 Personal Finance & Budget Tracker                                       |
|  Select or create a SQLite database before opening the tracker.             |
|                                                                             |
|  (•) Use Existing Database      ( ) Create New SQLite Database              |
|  +-----------------------------------------------------------------------+  |
|  | [Folder path input              ]  [Open Folder] (Tk folder picker)   |  |
|  | [Select DB from folder (.db/.sqlite/.sqlite3) dropdown              ]  | |
|  | [Or enter existing DB file path ]  [Browse File] (Tk file picker)     |  |
|  | [Open Selected Database (primary)]                                    |  |
|  +-----------------------------------------------------------------------+  |
|  -- OR (when "Create New SQLite Database" is selected) --                   |
|  +-----------------------------------------------------------------------+  |
|  | [Folder path input              ]  [Open Folder] (Tk folder picker)   |  |
|  | [New DB filename: finance_tracker_2026.db]  [ ] Overwrite existing    |  |
|  | [Create and Open Database (primary)] -> sqlite3.connect() -> rerun    |  |
|  +-----------------------------------------------------------------------+  |
+-----------------------------------------------------------------------------+
                                      |
                         set_active_db_path() + rerun
                                      v
+-----------------------------------------------------------------------------+
|  FIXED TOP NAVBAR (position: fixed; top: 0; single row)                     |
|  +--------------------------+--------------------+---------------+-------+  |
|  | 🏺🪙 Personal Finance & | FY 2026-27 •       | [Expenses]    | [⏻    | |
|  |    Budget Tracker        | finance_2026.db    | [Dashboard]   |  Exit]|  |
|  |                          |                    | [Portfolio..] |       |  |
|  |                          |                    | [Investments] |       |  |
|  |                          |                    | [Budgeting..] |       |  |
|  |                          |                    | [Eclectic]    |       |  |
|  +--------------------------+--------------------+---------------+-------+  |
+-----------------------------------------------------------------------------+
|  ACTIVE TAB CONTENT AREA (padding-top: 3.6rem)                              |
|                                                                             |
|   "Expenses Table"     --> render_table_tab(key_prefix="table_tab")         |
|   "Dashboard"          --> render_dashboard_tab(key_prefix="dash_tab")      |
|   "Portfolio Summary"  --> render_portfolio_tab(key_prefix=..., db_path=...)|
|   "Investments"        --> render_investments_tab(db_path)                  |
|   "Budgeting Template" --> render_template_tab(key_prefix=..., db_path=...) |
|   "Eclectic"           --> render_eclectic_tab(key_prefix=..., db_path=...) |
|                                                                             |
|   [⏻ Exit] clicked    --> _shutdown_app() -> st.session_state.clear()      |
|                          -> toast + 0.5s sleep -> os._exit(0)               |
+-----------------------------------------------------------------------------+
```

### 2. Database Startup Screen
The startup screen appears when no active database has been selected. Users can choose between two startup modes.

#### A. Use Existing Database
* Enter an existing database folder path.
* Open a native OS folder picker when available.
* Automatically scan the selected folder for SQLite files.
* Select a database from the dropdown.
* Alternatively, enter a complete database file path manually.
* Browse for a database using the native OS file picker.
* Validate the selected file before opening it.

Supported extensions:
* `.db`
* `.sqlite`
* `.sqlite3`

#### B. Create New SQLite Database
* Select a destination folder.
* Open the native OS folder picker when available.
* Enter a new database filename.
* Automatically append `.db` when no supported SQLite extension is provided.
* Optionally enable overwrite for an existing file.
* Initialize the database using SQLite.
* Activate the newly created database and rerun the application.

### 3. Fixed Top Navigation Bar
After database selection, the application displays a fixed, single-row navigation bar.

The navigation bar contains four sections:

| Section | Purpose |
| :--- | :--- |
| **Application Title** | Displays `Personal Finance & Budget Tracker` |
| **Database Information** | Displays the active financial year and database filename |
| **Navigation Menu** | Provides access to six application modules |
| **Exit Button** | Initiates application shutdown |

The active database information is displayed in the following format:

```text
FY 2026-27 • finance_2026.db
```

The Indian financial year is calculated automatically, starting in April and ending in March.

### 4. Application Module Routing
The navigation menu provides access to six modules:

| Navigation Tab | Function |
| :--- | :--- |
| **Expenses Table** | `render_table_tab()` |
| **Dashboard** | `render_dashboard_tab()` |
| **Portfolio Summary** | `render_portfolio_tab()` |
| **Investments** | `render_investments_tab()` |
| **Budgeting Template** | `render_template_tab()` |
| **Eclectic** | `render_eclectic_tab()` |

Each module is loaded dynamically based on the selected navigation option.

### 5. Application Shutdown
The Exit button initiates the shutdown process:
* Clear Streamlit session state.
* Display a shutdown notification using `st.toast()`.
* Wait briefly for `0.5` seconds.
* Terminate the application process using `os._exit(0)`.

---

## 📁 Project Structure

```text
arthkosh-tracker/
│
├── pyproject.toml
│   └── Package metadata, dependencies and CLI configuration
│
├── README.md
├── .gitignore
├── app.py
│   └── Root CLI wrapper launching the Streamlit application
│
├── ArthkoshTracker.bat
│   └── Optional Windows launcher
│
└── src/
    │
    ├── __init__.py
    │   └── Package version (__version__ = "1.0.0")
    │
    ├── streamlit_app.py
    │   └── Application entry point
    │
    ├── config.py
    │   └── Base directory, currency and active DB configuration
    │
    ├── gui.py
    │   └── Database startup screen, navbar and tab routing
    │
    ├── expenses_table.py
    │   └── Expense management and category filtering
    │
    ├── dashboard.py
    │   └── Dashboard cards and Altair charts
    │
    ├── portfolio_summary.py
    │   └── Financial, yearly and current-year summaries
    │
    ├── investments_tab.py
    │   └── Investment portfolio management
    │
    ├── budgeting_template.py
    │   └── Budget planning, subscriptions and EMI management
    │
    └── eclectic_tab.py
        └── Editable and color-coded HTML/JavaScript grid
```

---

## 🚀 Installation & Quick Start

### Prerequisites
* Python 3.10 or later (subject to actual dependency compatibility).
* `pip`.
* Windows, macOS, or Linux.

### Option 1: Install as a Python Package
1. Clone or download the repository.
2. Open a terminal in the project root directory.
3. Install ArthkoshTracker:

```bash
pip install -e .
```

4. Launch the application:

```bash
arthkoshtracker
```

#### Additional CLI Commands
Check the application version:

```bash
arthkoshtracker --version
```

Pass additional Streamlit arguments:

```bash
arthkoshtracker --server.headless true
```

### Option 2: Run Using `app.py`
Launch directly from the project root:

```bash
python app.py
```

### Option 3: Windows Batch Launcher
Windows users can double-click:

```text
ArthkoshTracker.bat
```

The optional launcher supports:
* Automatic virtual environment detection.
* Prompting when a virtual environment is unavailable.
* System Python fallback.
* Dependency installation from `requirements.txt`, when present.
* Automatic application launch.

### Access the Application
Once Streamlit starts, open:

```text
http://localhost:8501
```

---

## 💾 Data Storage & Backup

### Local SQLite Database
ArthkoshTracker uses local SQLite database files to store:
* Expense records.
* Expense categories.
* Investment records.
* Portfolio snapshots.
* Budget entries.
* Subscription and EMI information.
* Eclectic grid data.

No external cloud database is required.

### Separate Financial Profiles
Users can create and maintain separate database files.

Examples:

```text
databases/
│
├── personal_finance.db
├── family_finance.db
├── finance_tracker_2026.db
└── finance_tracker_2027.db
```

This allows users to maintain separate financial records for individuals, families, or different financial years.

### Backup Recommendations
* Close ArthkoshTracker before manually copying database files.
* Maintain backups on an external drive or secure backup folder.
* Keep multiple backup copies.
* Protect database files containing sensitive financial information.
* Periodically verify that backup files can be opened successfully.

> **Important:** Financial information is stored locally. Users are responsible for securing their database files and maintaining regular backups.

---

## 🛠️ Technology Stack

| Technology | Purpose |
| :--- | :--- |
| **Python** | Core application logic |
| **Streamlit** | User interface and application framework |
| **SQLite** | Local database storage |
| **Pandas** | Data handling and analysis |
| **Altair** | Interactive charts |
| **Plotly** | Portfolio visualizations |
| **Matplotlib** | Financial charts |
| **HTML / CSS** | Custom interface styling |
| **JavaScript** | Eclectic grid interactions |
| **Tkinter** | Native OS folder and file selection dialogs |

---

## 🔧 Development & Contribution

Contributions, suggestions, and bug reports are welcome.

To contribute:
1. Fork the repository.
2. Create a feature branch.
3. Implement your changes.
4. Test the application.
5. Submit a pull request with a description of your changes.

Please maintain compatibility with the existing SQLite database structure and application modules when modifying existing functionality.

---

## 📜 License

**MIT License**

---

### ArthkoshTracker

One place to track expenses, manage investments, plan budgets, and monitor your financial journey.

**Your Personal Finance. Your Family Budget. Your Financial Overview.**

