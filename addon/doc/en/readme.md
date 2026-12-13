![NVDA Logo](https://www.nvaccess.org/files/nvda/documentation/userGuide/images/nvda.ico)

# ThaiOCRPerfectMaker

Read Thai text from PDF and image files, save it as a text or Word file, check the spelling, and cut PDF pages, all from one shortcut.

**author:** chai chaimee

**url:** https://github.com/chaichaimee/ThaiOCRPerfectMaker

## Introduction

ThaiOCRPerfectMaker turns Thai text in PDF and image files into a text file or a Word file that you can read, search and edit. It uses the Open Thai OCR engine and works in the background, so NVDA stays responsive while a conversion is running.

You only need one shortcut. Press it on a file in File Explorer, or anywhere else to choose a file. The same shortcut also checks the spelling of a finished text or Word file and cuts pages out of a PDF file.

Long documents are no problem. You can pause a conversion, stop it and continue later, and the add-on carefully compares several readings of every line and uses a Thai dictionary to give you the most accurate result.

## Hot Keys

**Alt+Windows+O**

- Single Tap : Convert the selected PDF or image file to a text or Word file, or check the spelling of the selected text or Word file
- Double Tap : Open the ThaiOCRPerfectMaker settings
- Triple Tap : Cut the selected PDF file with PDF Cutter

The shortcut can be changed in the NVDA Input Gestures dialog, in the category named ThaiOCRPerfectMaker. The add-on does not run on secure screens.

## Features

### Convert a PDF or Image File

The add-on reads Thai text from PDF files and from these image types: PNG, JPG, JPEG, BMP, TIFF (including files with several pages), WebP, JP2 and PGM, PPM, PBM. The result is saved as a text file (.txt) or as a Word file (.docx), as you choose in the settings.

**Example:** A scanned book called book.pdf is selected in File Explorer. After the conversion, book.txt appears in the same folder, with a Page line before the text of every page.

**Step by step:**

1. Open File Explorer and select the PDF or image file.
2. Press Alt+Windows+O once.
3. A progress window opens. Wait while the pages are read one by one.
4. When the conversion is finished you hear two beeps and NVDA says how many pages were converted and where the result was saved.
5. Open the result file. If you turned on Open file when done, it opens by itself.

### Choose a File Anywhere

If File Explorer is not the active window, or the selected item is not a supported file, a Choose a PDF or image file dialog opens. It can show PDF and images together, PDF files only, or images only. It starts in the folder of the last file you converted. If you press the shortcut while a folder is selected in File Explorer, the dialog starts in that folder.

If the chosen file type is not supported, NVDA tells you to choose a PDF, PNG, JPG, BMP or TIFF file.

### Progress Window, Pause and Stop

While a file is converting, a progress window shows a list called Progress details. The first item is the file name and the second item is the current page and percentage, for example Page 3 of 20, 15%. Press Up Arrow and Down Arrow to read them. Below the list there is a progress bar and two buttons.

**Pause:** The page that is being read is finished first, then the conversion waits. The button changes to Resume. Press it again to continue.

**Stop:** Stops the conversion. The pages that are already finished are kept. Escape and the close button of the window work like Stop.

If you press Alt+Windows+O while a conversion is running, NVDA says that it is already converting a file and brings the progress window to the front. When the conversion ends, focus returns to the window you were working in.

### Continue a Stopped Conversion

The finished pages are saved on your computer while a conversion is running, so a long book is never lost if you stop it, NVDA closes, or the computer shuts down.

**Step by step:**

1. Stop the conversion, or let it be interrupted.
2. Later, choose the same file again with Alt+Windows+O.
3. A question appears: Continue the conversion? It tells you how many pages are already converted and from which page it would continue.
4. Choose Yes to continue from that page, or No to discard the saved progress and start again.

Saved progress is offered only when the file has not changed and the reading settings are the same as before: Accuracy, PDF resolution, Enhance image, Use Thai dictionary, Sans-serif fonts, and the pages to convert. Settings that only change the look of the result, such as Save as or Keep line breaks, can be changed freely before you continue.

### When the Conversion Is Finished

You hear two beeps and NVDA says Conversion completed with the number of pages and the full path of the saved file.

If the file name is already used, the new file gets a number: book (2).txt, book (3).txt, and so on, so nothing is overwritten. If the chosen save folder cannot be written to, the result is saved in a results folder in the add-on data folder instead, and NVDA announces that path.

If the dictionary finds words that look misspelled, NVDA also tells you how many suspicious words there are and reminds you to select the result file and press Alt+Windows+O to check them.

### First-Time Setup

The OCR components are not inside the add-on package. They are downloaded once, from their official sources, and checked for integrity before use. This needs an internet connection.

The download starts silently in the background when NVDA starts and something is missing. When it is finished NVDA says ThaiOCRPerfectMaker components are ready. If you start a conversion before that, the progress window shows the download progress and the conversion continues afterwards.

If the components were updated while NVDA was running, NVDA asks you to restart NVDA and try again. If the download fails, NVDA tells you to check the internet connection and try again.

The downloaded components, your settings, your dictionary and the saved progress are kept in your NVDA user configuration folder, under ChaiChaimee, then ThaiOCRPerfectMaker. Updating, removing or reinstalling the add-on does not delete them, so nothing has to be downloaded again.

### Spelling Check

Select a text file (.txt) or a Word file (.docx), usually the result of a conversion, and press Alt+Windows+O. The add-on looks for suspicious Thai words and opens the Spelling errors window. It finds three kinds of problems: words that the dictionary does not know, stray symbols or loose marks, and rare spellings, which are known words that appear only once or twice where the same document spells them another way far more often.

If nothing suspicious is found, NVDA says No spelling errors found. Otherwise NVDA says how many suspicious words were found and the window opens.

**Step by step:**

1. Select the .txt or .docx file in File Explorer and press Alt+Windows+O. You hear a short beep while the file is checked.
2. In the Misspelled words list, press Up Arrow and Down Arrow to move between the words.
3. Press Tab to the Sentence field to read the page, the line, how many times the word was found, and the full line where it appears. For a rare spelling, it also says which spelling the document uses more often.
4. Press Tab to the Suggestions list and choose a spelling. Suggestions are made only of words from the dictionary. If there is none, the list says No suggestion.
5. Press Enter to correct the word. Every place where the word appears in the file is changed and the file is saved at once. NVDA says Corrected to the new spelling and how many words are left.
6. If none of the suggestions is right, type the correct spelling in the Edit field and press Enter, or press the Replace with the edit field text button, which appears while the field holds text.
7. Press Escape or the OK button when you are done.

Before the first change, a backup copy of your file is made next to it with .bak added to the name. Corrections you accept are remembered and applied automatically in later conversions where they fit.

### Actions in the Spelling Errors Window

Open the Actions button, press the Applications key or Shift+F10 in either list, or use the context menu, to get these actions:

**Ignore:** Marks the word as correct. It is remembered and is not listed again in any document.

**Remove from the document:** Deletes the word from every place in the file.

**Add to the dictionary:** Adds the word to your own dictionary, so conversions and later checks accept it.

**Add words found 5 times or more to the dictionary:** After you confirm, adds every listed word that occurs five times or more. A word that occurs so often is most likely a name or a special term. The document itself is not changed.

**Save report spelling error:** This button writes all listed words to a text file next to the checked file, named like `book_spelling_errors.txt`. If that name exists, a number is added. For each word, the report lists how often it occurs, the suggestions, and the page and line of every place with the full line of text.

### PDF Cutter

PDF Cutter makes a new PDF file from some pages of a PDF file. The original file is never changed. The new file is saved in the same folder with `_split` added to the name, for example `book_split.pdf`, then `book_split_2.pdf`, and so on.

**Example:** To keep only pages 5 to 10 and page 14, set Cut to Selected, type 5-10, 14 in the Pages field, and set Keep to Selected pages.

**Step by step:**

1. Press Alt+Windows+O twice to open the settings, then choose PDF Cutter in the Section choice. Set the pages as described in PDF Cutter Settings below and confirm with OK.
2. In File Explorer, select the PDF file.
3. Press Alt+Windows+O three times.
4. You hear a beep, and when the new file is ready NVDA says Created with the new file name and the number of pages in it.

If no PDF file is selected in File Explorer, NVDA says Select a PDF file in File Explorer first. If no page was selected, or the pages do not exist in the file, NVDA tells you so and asks you to check the PDF Cutter settings.

### OCR Settings

Open the settings with a double tap of Alt+Windows+O, or open NVDA settings and choose the ThaiOCRPerfectMaker category. The Section choice at the top switches between OCR and PDF Cutter. The OCR section has these options:

**Save as:** Text (.txt) or Word (.docx). The default is Text. Word files use the Tahoma font and A4 pages, and footnotes are written in a smaller size.

**Add page numbers:** Writes a Page line, for example Page 12, before the text of every page. On by default. The spelling check uses these lines to tell you the page of every word.

**Pages:** All, Range or Selected. With Range, type the From page and the To page. An empty From page means the first page and an empty To page means the last page. With Selected, type the Page list, for example 5, 10, 15 or 3, 8-12. If the pages are not in the file, NVDA says The page range is outside the file.

**Keep line breaks:** Keeps every line as it is printed in the original. When it is off, the lines of a paragraph are joined into one line. On by default.

**Indent paragraphs:** A line that is indented in the original starts with an indent in the result. On by default. Indent with chooses Two spaces or one Tab.

**Blank line between paragraphs:** Puts an empty line between paragraphs. On by default. A paragraph that follows a large gap in the original still gets an empty line in a text file when this option is off.

**Clean up symbols:** Tidies punctuation and special characters: curly quotation marks, three dots, spaces before and after punctuation, invisible characters, and rows that hold nothing but stray symbols. On by default.

**Remove headers and footers:** Leaves out running titles and page numbers printed at the top or bottom of each page. Off by default.

**Columns:** Auto or One column. Choose One column for pages with a single column of text so that lines are never swapped between columns.

**Enhance image:** Off, Auto or Always. Cleans up poor scans by removing a color cast and uneven lighting and by improving contrast and sharpness. Auto does this only for pages that need it. The default is Auto.

**Accuracy:** Fast, Normal, High or Highest. Fast reads every page once. Normal reads again only the lines it is unsure about. High reads every page at three sizes and compares each line. Highest does the same at five sizes. High is about three times slower and Highest about five times slower than Fast. The default is Highest.

**PDF resolution (DPI):** From 100 to 400, default 200. It sets the resolution used to draw PDF pages before reading them.

**Save folder:** The folder for the result file. Leave it empty to save next to the original file. Browse opens a folder chooser.

**File name:** A name pattern for the result. You can use `{filename}` for the original name without extension, `{ext}` for the original extension, `{date}` for the date as year-month-day, and `{time}` for the time as hour-minute-second. The default is `{filename}`.

**Open file when done:** Opens the result as soon as it is saved. Off by default.

**Sans-serif fonts (Kanit, Prompt):** Turn this on when the document is printed in a font without loops, such as Kanit or Prompt. It uses a second reading model made for those fonts. Off by default.

**Threads (1-4):** How many processor threads are used for reading. The default is 1.

**Fix vowels from the document:** The three Thai vowels with the upper marks are often confused by OCR. This option compares every reading with how the rest of the document spells the same letters and corrects the clear minority. On by default.

**Use Thai dictionary:** Uses the Thai dictionary to choose between readings, repair vowels, correct known mistakes and count the suspicious words. On by default.

**New words and Add to dictionary:** Type new words, one per line, and press the Add to dictionary button. NVDA says how many words were added, how many were already in the dictionary, and how many were ignored because they have no Thai letters. Your words are kept in your own dictionary file.

**Convert footnotes:** Finds the small notes at the bottom of a page and writes them as separate paragraphs after the page text. On by default. When it is off, footnotes are left out of the result.

### PDF Cutter Settings

Choose PDF Cutter in the Section choice of the settings to see these options:

**Cut:** Range or Selected. With Range, type the From page and the To page. An empty From page means the first page and an empty To page means the last page. With Selected, type the Pages, for example 5-10, 14, 20.

**Keep:** Selected pages makes the new file hold only the pages you named. All except selected makes the new file hold every other page.

### How the Add-on Reaches the Best Result

With Accuracy set to Normal, High or Highest, doubtful lines are read again at other sizes and the best reading is chosen. Lines are doubtful when the engine is unsure, when marks are in an impossible order, when letters seem to be missing for the width of the line, or when the dictionary does not know many of the letters.

After all pages are read, spellings are settled using the whole document. Vowels are voted from the rest of the document, the dictionary repairs vowels, known mistakes are corrected, and words that occur once or twice are corrected when exactly one small change gives a dictionary word that the document uses elsewhere. Corrections that you accept in the Spelling errors window are added to these known mistakes.

The conversion works at a low priority in the background, so you can keep using your computer while it runs.

## Acknowledgements

Sincere thanks to the developers of the Open Thai OCR 2.0 project, iApp Technology and the OpenThai team, for creating this free and open Thai OCR model. ThaiOCRPerfectMaker is built on their work, and without it this add-on would not exist.

Open Thai OCR 2.0: https://iapp.co.th/en/openmodels/openthai2p0-ocr-text

Hugging Face: https://huggingface.co/iapp/OpenThai2.0-OCR-Text

## Support Me

If this tool has made your life easier, consider fueling the next update with a small donation.

[![Support me](https://img.shields.io/badge/Donate-Support%20Me-blue?style=for-the-badge&logo=stripe)](https://buy.stripe.com/dRm9AU1xQ3Ds22N6VK1VK01)

Your support means the world. Let's build something great together

© 2026 Chai Chaimee NVDA Add-on Released under GNU GPL
