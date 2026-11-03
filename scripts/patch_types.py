path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/frontend/src/lib/types.ts"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

target = """export interface AssessmentSubmitRequest {
  answers: Record<string, number>;
}"""

replacement = """export interface AssessmentAnswerItem {
  question_id: number;
  selected_option: number | string;
}

export interface AssessmentSubmitRequest {
  answers: AssessmentAnswerItem[] | Record<string, number>;
}"""

if target in text:
    text = text.replace(target, replacement, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print("types.ts updated successfully")
else:
    print("Target not found in types.ts")
