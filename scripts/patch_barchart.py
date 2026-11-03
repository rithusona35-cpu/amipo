path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/frontend/src/components/SkillScoreBarChart.tsx"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

target = """  const skillsList = Array.isArray(skillScores) ? skillScores : Object.values(skillScores || {});

  if (skillsList.length === 0) {
    return (
      <div className="bg-white rounded-2xl p-6 border border-slate-200 text-center text-slate-500">
        No skill score data available.
      </div>
    );
  }

  // Calculate high-level stats
  const totalEarned = skillsList.reduce((acc, s) => acc + s.marks_obtained, 0);
  const totalPossible = skillsList.reduce((acc, s) => acc + s.total_marks, 0);
  const computedAvg = totalPossible > 0 ? Math.round((totalEarned / totalPossible) * 100) : 0;
  const displayOverall = overallScore !== undefined ? Math.round(overallScore) : computedAvg;

  const proficientCount = skillsList.filter(s => s.percentage >= 75).length;
  const needsImprovementCount = skillsList.filter(s => s.percentage < 50).length;"""

replacement = """  const rawList = Array.isArray(skillScores) ? skillScores : Object.values(skillScores || {});
  const seenSkills = new Set<string>();
  const skillsList: SkillScoreItem[] = [];
  for (const item of rawList) {
    if (!item) continue;
    const key = (typeof item === 'object' && item.skill_id !== undefined) 
      ? String(item.skill_id) 
      : (typeof item === 'object' && item.skill_name ? item.skill_name : String(item));
    if (!seenSkills.has(key)) {
      seenSkills.add(key);
      if (typeof item === 'object') {
        skillsList.push(item);
      } else {
        skillsList.push({
          skill_id: 0,
          skill_name: key,
          marks_obtained: 0,
          total_marks: 10,
          percentage: Number(item) || 0,
        });
      }
    }
  }

  if (skillsList.length === 0) {
    return (
      <div className="bg-white rounded-2xl p-6 border border-slate-200 text-center text-slate-500">
        No skill score data available.
      </div>
    );
  }

  // Calculate high-level stats
  const totalEarned = skillsList.reduce((acc, s) => acc + (s.marks_obtained || 0), 0);
  const totalPossible = skillsList.reduce((acc, s) => acc + (s.total_marks || 0), 0);
  const computedAvg = totalPossible > 0 ? Math.round((totalEarned / totalPossible) * 100) : 0;
  const displayOverall = overallScore !== undefined ? Math.round(overallScore) : computedAvg;

  const proficientCount = skillsList.filter(s => (s.percentage || 0) >= 75).length;
  const needsImprovementCount = skillsList.filter(s => (s.percentage || 0) < 50).length;"""

if target in text:
    text = text.replace(target, replacement, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print("SkillScoreBarChart.tsx patched successfully")
else:
    print("Target not found in SkillScoreBarChart.tsx")
