path = r"C:/Users/AnbuRithu/OneDrive/Desktop/NCCT-Ecosystem-GitHub-Ready/frontend/src/app/trainee/courses/[id]/player/page.tsx"
with open(path, "r", encoding="utf-8") as f:
    text = f.read()

# 1. Imports
target_imp = "import {\n  EnrolledCourse,\n  ContentItem,\n  CourseProgress,\n  ModuleContentStatus,\n  ContentItemWithStatus\n} from '../../../../../lib/types';"
repl_imp = """import {
  EnrolledCourse,
  ContentItem,
  CourseProgress,
  ModuleContentStatus,
  ContentItemWithStatus,
  AssessmentResponse,
  AssessmentSubmitResponse,
  AssessmentAnswerItem
} from '../../../../../lib/types';
import SkillScoreBarChart from '../../../../../components/SkillScoreBarChart';"""

if target_imp in text:
    text = text.replace(target_imp, repl_imp, 1)

# Add Target, X, Check to lucide imports
text = text.replace("  BookOpen\n} from 'lucide-react';", "  BookOpen,\n  Target,\n  X\n} from 'lucide-react';")

# 2. Add states for assessments
target_state = "  const [isMarkingComplete, setIsMarkingComplete] = useState(false);\n  const [toastMessage, setToastMessage] = useState<string | null>(null);"
repl_state = """  const [isMarkingComplete, setIsMarkingComplete] = useState(false);
  const [toastMessage, setToastMessage] = useState<string | null>(null);

  // Assessment Quiz State
  const [assessments, setAssessments] = useState<AssessmentResponse[]>([]);
  const [activeAssessment, setActiveAssessment] = useState<AssessmentResponse | null>(null);
  const [assessmentAnswers, setAssessmentAnswers] = useState<Record<number, number>>({});
  const [isSubmittingAssessment, setIsSubmittingAssessment] = useState(false);
  const [assessmentResult, setAssessmentResult] = useState<AssessmentSubmitResponse | null>(null);
  const [showAssessmentModal, setShowAssessmentModal] = useState(false);
  const [assessmentError, setAssessmentError] = useState<string | null>(null);"""

if target_state in text:
    text = text.replace(target_state, repl_state, 1)

# 3. In loadData, load assessments
target_load = """      // 2. Fetch progress
      const progressList = await authApi.getCourseProgress('me');
      const p = progressList.find((item) => item.programme_id === programmeId);
      if (p) setCourseProgress(p);"""

repl_load = """      // 2. Fetch progress
      const progressList = await authApi.getCourseProgress('me');
      const p = progressList.find((item) => item.programme_id === programmeId);
      if (p) setCourseProgress(p);

      // 2b. Fetch course assessments
      try {
        const assList = await authApi.getCourseAssessments(programmeId);
        setAssessments(assList);
      } catch (err) {
        console.error('Failed to load course assessments:', err);
      }"""

if target_load in text:
    text = text.replace(target_load, repl_load, 1)

# 4. Add assessment handlers
target_nav = "  const navigateTo = (target: { item: ContentItem; moduleId: number; moduleTitle: string }) => {"
repl_nav = """  const handleSelectAssessment = (ass: AssessmentResponse) => {
    setActiveItem(null);
    setActiveAssessment(ass);
    setAssessmentAnswers({});
    setAssessmentResult(null);
    setAssessmentError(null);
  };

  const handleSelectOption = (qId: number, optIdx: number) => {
    if (assessmentResult) return;
    setAssessmentAnswers(prev => ({ ...prev, [qId]: optIdx }));
  };

  const handleSubmitAssessment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeAssessment) return;
    setIsSubmittingAssessment(true);
    setAssessmentError(null);
    try {
      const formattedAnswers: AssessmentAnswerItem[] = Object.entries(assessmentAnswers).map(([qId, optIdx]) => ({
        question_id: Number(qId),
        selected_option: ['A', 'B', 'C', 'D'][optIdx] ?? optIdx,
      }));
      const res = await authApi.submitAssessment(activeAssessment.id, formattedAnswers);
      setAssessmentResult(res);
      setShowAssessmentModal(true);
      setToastMessage(`Assessment evaluated! Overall Score: ${res.overall_score}%`);
    } catch (err: any) {
      setAssessmentError(err.message || 'Failed to submit assessment');
    } finally {
      setIsSubmittingAssessment(false);
    }
  };

  const navigateTo = (target: { item: ContentItem; moduleId: number; moduleTitle: string }) => {
    setActiveAssessment(null);"""

if target_nav in text:
    text = text.replace(target_nav, repl_nav, 1)

# 5. In main player column, handle activeAssessment
target_player_col = """            {activeItem ? (
              <div className="bg-white rounded-3xl border border-slate-200 p-6 sm:p-8 shadow-sm space-y-6">"""

repl_player_col = """            {activeAssessment ? (
              <div className="bg-white rounded-3xl border border-slate-200 p-6 sm:p-8 shadow-sm space-y-6" id="assessment-quiz-player">
                {/* Active Assessment Header */}
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-4 border-b border-slate-100">
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="uppercase text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-indigo-100 text-indigo-800 flex items-center gap-1">
                        <Award className="w-3 h-3" />
                        Skill Assessment Quiz
                      </span>
                      <span className="text-xs text-slate-500 font-mono">
                        {activeAssessment.total_questions} Questions • {activeAssessment.total_marks} Marks
                      </span>
                    </div>
                    <h2 className="text-xl font-extrabold text-slate-900">{activeAssessment.title}</h2>
                  </div>

                  <Link
                    href={`/trainee/assessment/${activeAssessment.id}`}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-200 text-slate-600 hover:bg-slate-50 text-xs font-semibold transition"
                  >
                    <span>Dedicated Full Screen</span>
                    <ExternalLink className="w-3.5 h-3.5" />
                  </Link>
                </div>

                {assessmentError && (
                  <div className="p-3.5 rounded-xl bg-red-50 border border-red-200 text-red-700 text-xs font-medium">
                    {assessmentError}
                  </div>
                )}

                {/* Questions Form */}
                <form onSubmit={handleSubmitAssessment} className="space-y-5">
                  {activeAssessment.questions.map((q, idx) => {
                    const isAnswered = assessmentAnswers[q.id] !== undefined;
                    return (
                      <div
                        key={q.id}
                        className={`p-5 rounded-2xl border transition space-y-3 ${
                          isAnswered ? 'border-indigo-200 bg-indigo-50/20' : 'border-slate-200 bg-white'
                        }`}
                      >
                        <div className="flex items-start justify-between gap-3">
                          <div className="flex items-baseline gap-2">
                            <span className="w-6 h-6 rounded-full bg-slate-900 text-white font-mono text-xs flex items-center justify-center shrink-0">
                              {idx + 1}
                            </span>
                            <h4 className="text-sm font-bold text-slate-900 leading-snug">{q.text}</h4>
                          </div>
                          <span className="text-[11px] font-mono font-bold text-indigo-700 bg-indigo-50 px-2 py-0.5 rounded-md shrink-0">
                            {q.skill_name} • {q.marks} pts
                          </span>
                        </div>

                        {/* Options */}
                        <div className="grid grid-cols-1 gap-2 pt-1">
                          {q.options.map((optText, optIdx) => {
                            const isSelected = assessmentAnswers[q.id] === optIdx;
                            return (
                              <button
                                key={optIdx}
                                type="button"
                                onClick={() => handleSelectOption(q.id, optIdx)}
                                className={`text-left p-3 rounded-xl border text-xs font-medium transition flex items-center gap-3 cursor-pointer ${
                                  isSelected
                                    ? 'border-indigo-600 bg-indigo-50 text-indigo-950 font-bold shadow-2xs'
                                    : 'border-slate-200/80 bg-white hover:bg-slate-50 text-slate-700'
                                }`}
                              >
                                <span className={`w-5 h-5 rounded-full text-[11px] font-bold flex items-center justify-center shrink-0 border ${
                                  isSelected ? 'border-indigo-600 bg-indigo-600 text-white' : 'border-slate-300 text-slate-500'
                                }`}>
                                  {['A', 'B', 'C', 'D'][optIdx] || optIdx}
                                </span>
                                <span>{optText}</span>
                              </button>
                            );
                          })}
                        </div>
                      </div>
                    );
                  })}

                  {/* Submit Action */}
                  <div className="pt-2 flex items-center justify-between border-t border-slate-100">
                    <span className="text-xs text-slate-500">
                      {Object.keys(assessmentAnswers).length} of {activeAssessment.questions.length} answered
                    </span>

                    <button
                      type="submit"
                      disabled={isSubmittingAssessment || Object.keys(assessmentAnswers).length === 0}
                      className="px-6 py-2.5 bg-indigo-600 text-white rounded-xl text-xs font-bold hover:bg-indigo-700 transition shadow-md shadow-indigo-200 disabled:opacity-50 flex items-center gap-2 cursor-pointer"
                      id="btn-submit-assessment"
                    >
                      {isSubmittingAssessment ? (
                        <>
                          <Loader2 className="w-3.5 h-3.5 animate-spin" />
                          <span>Grading Assessment...</span>
                        </>
                      ) : (
                        <>
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          <span>Submit Assessment</span>
                        </>
                      )}
                    </button>
                  </div>
                </form>
              </div>
            ) : activeItem ? (
              <div className="bg-white rounded-3xl border border-slate-200 p-6 sm:p-8 shadow-sm space-y-6">"""

if target_player_col in text:
    text = text.replace(target_player_col, repl_player_col, 1)

# 6. In curriculum sidebar, add Assessments section
target_sidebar_end = """                        ))}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>"""

repl_sidebar_end = """                        ))}
                      </div>
                    </div>
                  );
                })}

                {/* Course Assessments Section */}
                {assessments.length > 0 && (
                  <div className="pt-4 border-t border-slate-200 space-y-2">
                    <div className="flex items-center justify-between text-xs font-bold text-slate-800">
                      <span className="flex items-center gap-1.5">
                        <Award className="w-4 h-4 text-indigo-600" />
                        Skill Assessments &amp; Exams
                      </span>
                      <span className="text-[10px] text-slate-400 font-mono">{assessments.length} Total</span>
                    </div>

                    <div className="space-y-2">
                      {assessments.map((ass) => {
                        const isSelected = activeAssessment?.id === ass.id;
                        return (
                          <div
                            key={ass.id}
                            onClick={() => handleSelectAssessment(ass)}
                            className={`p-3 rounded-2xl border text-xs transition cursor-pointer flex items-center justify-between gap-2 ${
                              isSelected
                                ? 'border-indigo-600 bg-indigo-50 font-bold text-indigo-950 shadow-xs'
                                : 'border-slate-200 bg-slate-50/50 hover:bg-slate-100/70 text-slate-800'
                            }`}
                            id={`btn-select-assessment-${ass.id}`}
                          >
                            <div className="flex items-center gap-2 min-w-0">
                              <Sparkles className="w-3.5 h-3.5 text-indigo-600 shrink-0" />
                              <div className="min-w-0">
                                <span className="font-bold truncate block">{ass.title}</span>
                                <span className="text-[10px] text-slate-500 font-mono">
                                  {ass.total_questions} Questions • {ass.total_marks} Marks
                                </span>
                              </div>
                            </div>

                            <button
                              type="button"
                              className="px-2.5 py-1 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-[11px] font-bold shrink-0 transition"
                            >
                              {isSelected ? 'Active' : 'Take Quiz'}
                            </button>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>"""

if target_sidebar_end in text:
    text = text.replace(target_sidebar_end, repl_sidebar_end, 1)

# 7. Add Assessment Submit Modal overlay before closing tags
modal_player_jsx = """
        {/* SUBMISSION RESULT MODAL */}
        {showAssessmentModal && assessmentResult && (
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/60 backdrop-blur-sm animate-fadeIn" id="assessment-submit-modal">
            <div className="bg-white rounded-3xl max-w-2xl w-full p-6 sm:p-8 shadow-2xl border border-slate-100 max-h-[90vh] overflow-y-auto space-y-6">
              <div className="flex items-center justify-between pb-3 border-b border-slate-100">
                <div className="flex items-center gap-2.5">
                  <span className="p-2 rounded-xl bg-emerald-50 text-emerald-600">
                    <Award className="w-5 h-5" />
                  </span>
                  <div>
                    <h3 className="text-lg font-bold text-slate-900">Assessment Evaluation Complete</h3>
                    <p className="text-xs text-slate-500">
                      Submitted at {new Date(assessmentResult.submitted_at).toLocaleTimeString()} • Trainee: {assessmentResult.trainee_id}
                    </p>
                  </div>
                </div>
                <button
                  onClick={() => setShowAssessmentModal(false)}
                  className="p-1.5 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-100 transition cursor-pointer"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>

              {/* Score Overview */}
              <div className="bg-gradient-to-br from-indigo-50/60 to-slate-50 rounded-2xl p-5 border border-indigo-100/60 flex items-center justify-between">
                <div>
                  <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Overall Score</span>
                  <div className="text-2xl font-black text-slate-900 mt-0.5">
                    {assessmentResult.total_marks_earned} / {assessmentResult.total_marks_possible} pts
                  </div>
                </div>
                <div className="text-right">
                  <span className="text-3xl font-black text-indigo-700">{assessmentResult.overall_score}%</span>
                  <div className="text-xs font-bold text-emerald-600">
                    {assessmentResult.overall_score >= 60 ? 'Competency Verified' : 'Needs Reinforcement'}
                  </div>
                </div>
              </div>

              {/* Per-skill Score Breakdown */}
              <SkillScoreBarChart
                skillScores={assessmentResult.skill_wise_score}
                overallScore={assessmentResult.overall_score}
                title="Skill-Wise Breakdown"
                subtitle="Scores per skill dimension recorded for Dynamic Skill Passport & Skill-Gap engine"
              />

              {/* Modal Actions */}
              <div className="flex flex-col sm:flex-row items-center justify-between gap-3 pt-3 border-t border-slate-100">
                <div className="flex items-center gap-2 w-full sm:w-auto">
                  <Link
                    href="/trainee/skill-passport"
                    className="flex-1 sm:flex-initial px-4 py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-bold transition flex items-center justify-center gap-1.5 shadow-sm"
                    id="modal-btn-passport"
                  >
                    <Sparkles className="w-3.5 h-3.5" />
                    <span>View Skill Passport</span>
                  </Link>
                  <Link
                    href="/trainee/skill-gap"
                    className="flex-1 sm:flex-initial px-4 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold transition flex items-center justify-center gap-1.5 shadow-sm"
                    id="modal-btn-skill-gap"
                  >
                    <Target className="w-3.5 h-3.5" />
                    <span>Check Skill Gap</span>
                  </Link>
                </div>

                <button
                  onClick={() => setShowAssessmentModal(false)}
                  className="w-full sm:w-auto px-4 py-2.5 rounded-xl border border-slate-200 text-slate-600 hover:bg-slate-50 text-xs font-bold transition text-center cursor-pointer"
                >
                  Close &amp; Review
                </button>
              </div>
            </div>
          </div>
        )}
"""

target_closing = "        </div>\n      </div>\n    </ProtectedRoute>\n  );\n}"
if target_closing in text:
    text = text.replace(target_closing, modal_player_jsx + "\n" + target_closing, 1)

with open(path, "w", encoding="utf-8") as f:
    f.write(text)
print("player page.tsx patched successfully")
