"""Builds the empty stories.xlsx that students fill in. Run: python tests/make_excel.py"""
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import CHARS_PER_MINUTE, MAX_CHARS, MIN_CHARS, ROOT, SETTINGS  # noqa: E402

DAYS = 366
HEAD, SOFT, TYPE = "1F4E5F", "F3F6F7", "FFF9E5"
FONT = "Nirmala UI"
HELP = {
    "Picture style": "How the pictures look.",
    "Video shape": "Tall is for Shorts and Reels. Wide is for a normal YouTube video.",
    "Video length": "About 800 letters of story make 1 minute. The Stories tab shows the minutes for each day.",
    "Voice": "Who reads the story.",
    "Subtitles": "Shows the Hindi words at the bottom of the video.",
    "Daily video time": "When the video should reach you on Telegram, India time. You can also type a time like 7:30 PM.",
    "Type of story": "Choose 'One continuing story' if the same people come every day. Their faces will stay the same.",
}
EXAMPLE = [
    (1, "नीली रोशनी", "एक छोटे से गाँव में रवि नाम का लड़का रहता था। उसे रात को तारे देखना बहुत पसंद था। एक रात उसने खेत के ऊपर "
        "एक अजीब नीली रोशनी देखी! वह दौड़कर वहाँ पहुँचा, तो घास के बीच एक पुरानी संदूक चमक रही थी। संदूक के अंदर उसके दादाजी की "
        "लिखी हुई एक चिट्ठी थी। चिट्ठी में लिखा था, \"सच्चा खज़ाना सोना नहीं, ज्ञान है।\" उस दिन के बाद रवि रोज़ मन लगाकर पढ़ने लगा।"),
    (2, "आख़िरी बस", "रात के ग्यारह बजे थे। बस स्टॉप पर मीना अकेली खड़ी थी। बारिश तेज़ हो रही थी और सड़क पर कोई नहीं था। तभी दूर से एक पुरानी "
        "लाल बस आती दिखाई दी। दरवाज़ा खुला, और ड्राइवर ने मुस्कुराकर कहा, \"बेटी, यह आज की आख़िरी बस है।\" मीना चढ़ गई। घर पहुँचकर उसने माँ को "
        "बताया। माँ चुप हो गईं। फिर बोलीं, \"वह लाल बस तो दस साल पहले बंद हो गई थी।\""),
]


def style_head(tab, count):
    for column in range(1, count + 1):
        cell = tab.cell(1, column)
        cell.font = Font(name=FONT, bold=True, color="FFFFFF", size=12)
        cell.fill = PatternFill("solid", fgColor=HEAD)
        cell.alignment = Alignment(vertical="center", horizontal="left", wrap_text=True, indent=1)
    tab.row_dimensions[1].height = 30
    tab.sheet_view.showGridLines = False


def build():
    line = Side(style="thin", color="D5DDE0")
    box = Border(left=line, right=line, top=line, bottom=line)
    top = Alignment(horizontal="left", vertical="top", wrap_text=True, indent=1)
    book = Workbook()

    # ----- Stories -----
    stories = book.active
    stories.title = "Stories"
    stories.append(["Day", "Title", "Story (write in Hindi)", "Minutes", "Check"])
    style_head(stories, 5)
    for column, width in zip("ABCDE", (8, 30, 95, 11, 30)):
        stories.column_dimensions[column].width = width
    stories.freeze_panes = "A2"
    wanted = "IFERROR(VALUE(LEFT(Settings!$B$4,FIND(\" \",Settings!$B$4)-1)),2)"
    for row in range(2, DAYS + 2):
        stories.cell(row, 1, row - 1)
        size = f"LEN(TRIM(C{row}))"
        stories.cell(row, 4, f'=IF({size}=0,"",ROUND({size}/{CHARS_PER_MINUTE},1))')
        stories.cell(row, 5, f'=IF({size}=0,IF(LEN(TRIM(B{row}))=0,"","Write the story"),IF({size}<{MIN_CHARS},"Too short, write more",'
                             f'IF({size}>{MAX_CHARS},"Too long, split into 2 days",IF(D{row}<0.8*{wanted},"OK, but shorter than you chose",'
                             f'IF(D{row}>1.25*{wanted},"OK, but longer than you chose","OK")))))')
        for column in range(1, 6):
            cell = stories.cell(row, column)
            cell.font = Font(name=FONT, size=12 if column < 4 else 11, color="000000" if column < 4 else "555555")
            cell.alignment = top
            cell.border = box
            cell.fill = PatternFill("solid", fgColor="FFFFFF" if column in (2, 3) else SOFT)
    red, green = PatternFill("solid", bgColor="F8D0CB"), PatternFill("solid", bgColor="D5EDDB")
    stories.conditional_formatting.add(f"E2:E{DAYS + 1}", FormulaRule(formula=['OR(LEFT($E2,3)="Too",LEFT($E2,5)="Write")'], fill=red))
    stories.conditional_formatting.add(f"E2:E{DAYS + 1}", FormulaRule(formula=['LEFT($E2,2)="OK"'], fill=green))

    # ----- Settings -----
    settings = book.create_sheet("Settings")
    settings.append(["Setting", "Your choice (click to change)", "What it means"])
    style_head(settings, 3)
    for column, width in zip("ABC", (22, 34, 80)):
        settings.column_dimensions[column].width = width
    lists = book.create_sheet("Lists")
    lists.sheet_state = "hidden"
    hours = [f"{h % 12 or 12}:00 {'AM' if h < 12 else 'PM'}" for h in range(6, 23)]
    for index, (name, (allowed, usual)) in enumerate(SETTINGS.items(), 1):
        row = index + 1
        settings.append([name, usual, HELP[name]])
        settings.row_dimensions[row].height = 40
        for column in range(1, 4):
            cell = settings.cell(row, column)
            cell.font = Font(name=FONT, size=12, bold=column == 1, color="555555" if column == 3 else "000000")
            cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True, indent=1)
            cell.border = box
        settings.cell(row, 2).fill = PatternFill("solid", fgColor=TYPE)
        choices = allowed or hours
        for i, choice in enumerate(choices, 1):
            lists.cell(i, index, choice)
        letter = lists.cell(1, index).column_letter
        rule = DataValidation(type="list", formula1=f"=Lists!${letter}$1:${letter}${len(choices)}", allow_blank=False)
        rule.showErrorMessage = allowed is not None  # any time may be typed
        rule.errorTitle, rule.error = "Pick from the list", "Please click the small arrow and pick one of the choices."
        settings.add_data_validation(rule)
        rule.add(f"B{row}")
        if name == "Daily video time":
            settings.cell(row, 2).number_format = "h:mm AM/PM"
    assert settings["A4"].value == "Video length"  # the Stories tab reads B4

    # ----- Example -----
    example = book.create_sheet("Example")
    example.append(["Day", "Title", "Story (this is only an example, no video is made from this tab)"])
    style_head(example, 3)
    for column, width in zip("ABC", (8, 30, 110)):
        example.column_dimensions[column].width = width
    for entry in EXAMPLE:
        example.append(entry)
        for cell in example[example.max_row]:
            cell.font, cell.alignment, cell.border = Font(name=FONT, size=12), top, box
        example.row_dimensions[example.max_row].height = 80

    target = ROOT / "stories.xlsx"
    book.save(target)
    print("Saved", target.name)


if __name__ == "__main__":
    build()
