/* Gindee web app — vanilla JS, no build step.
   Talks to the FastAPI JSON API under /api. All server/user text is escaped
   with esc() before it reaches innerHTML. */
(function () {
'use strict';

/* ------------------------------------------------------------------ *
 * Storage + identity
 * ------------------------------------------------------------------ */
var mem = {};
function store(k, v) {
  try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); }
  catch (e) { if (v === undefined) return mem[k] || null; mem[k] = v; }
}
function uuid() {
  if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, function (c) {
    var r = Math.random() * 16 | 0; return (c === 'x' ? r : (r & 3 | 8)).toString(16);
  });
}
var DEVICE_ID = store('gindee.uid');
if (!DEVICE_ID) { DEVICE_ID = uuid(); store('gindee.uid', DEVICE_ID); }

/* ------------------------------------------------------------------ *
 * API
 * ------------------------------------------------------------------ */
function api(path, opts) {
  opts = opts || {};
  var headers = {};
  var body = opts.body;
  if (body && !(body instanceof FormData)) { headers['Content-Type'] = 'application/json'; body = JSON.stringify(body); }
  return fetch('/api' + path, { method: opts.method || 'GET', headers: headers, body: body, credentials: 'same-origin' })
    .then(function (r) {
      return r.text().then(function (txt) {
        var data = null; try { data = txt ? JSON.parse(txt) : null; } catch (e) { data = null; }
        if (!r.ok) {
          var err = new Error('HTTP ' + r.status);
          err.status = r.status;
          err.detail = data && data.detail;
          if ((err.detail === 'line_session_expired' || err.detail === 'auth_session_expired') && S.me) location.reload();
          throw err;
        }
        return data;
      });
    });
}

/* ------------------------------------------------------------------ *
 * i18n
 * ------------------------------------------------------------------ */
var T = {
  en: {
    auth_title: 'Welcome to Gindee', auth_sub: 'Sign in to keep your meals and progress saved across devices.',
    auth_username: 'Username', auth_password: 'Password', auth_signin: 'Sign in', auth_create: 'Create account',
    auth_new: 'New to Gindee?', auth_have: 'Already have an account?', auth_switch_create: 'Create an account',
    auth_switch_login: 'Sign in', auth_or: 'or', auth_line_help: 'Open your Gindee LINE chat and send “Connect GinDee”. The bot will reply with a one-time sign-in link. Open that link to finish signing in.',
    auth_line_command: 'Send this message in the chat:', auth_open_line: 'Open LINE chat',
    auth_error_taken: 'That username is already in use.', auth_error_invalid: 'Username or password is incorrect.',
    auth_error_password: 'Use a password with at least 10 characters.',
    auth_error_limited: 'Too many attempts. Try again in 15 minutes.', auth_password_note: 'Password reset is not available yet. Keep your password somewhere safe.',
    auth_signout: 'Sign out', account: 'Account',
    password_change: 'Change password', password_current: 'Current password', password_new: 'New password', password_confirm: 'Confirm new password',
    password_mismatch: 'The new passwords do not match.', password_updated: 'Password updated.', password_current_invalid: 'Current password is incorrect.',
    line_signin: 'Continue with LINE', line_connected: 'Connected',
    line_signin_help: 'Open the shared diary for your LINE account.',
    line_connecting: 'Connecting to LINE…', line_retry: 'Couldn’t sign in. Please try again.',
    line_link_expired: 'This link expired. Send Connect GinDee in LINE for a new link.',
    line_signout: 'Sign out of LINE', line_connect_hint: 'Send Connect GinDee to the LINE bot, then open its sign-in link.',
    food_swaps: 'Food swaps', swap_sodium: 'Less sodium', swap_protein: 'More protein',
    swap_fish: 'Ask for less fish sauce', swap_sauce: 'Ask for less sauce', swap_chicken: 'Ask for extra chicken', swap_custom: 'Add a protein you already eat',
    swap_benefit_fish: 'Keep the Thai basil and chilli. Using less fish sauce can reduce sodium.',
    swap_benefit_sauce: 'If this dish comes with a salty sauce, ask for less or get it on the side.',
    swap_benefit_chicken: 'Keep the rice and seasoning. An extra helping of chicken adds protein and calories.',
    swap_benefit_custom: 'Choose a protein that fits your preferences and enter the totals for the dish as eaten.',
    swap_order: 'Say it when you order', swap_phrase_fish: 'กะเพราไก่ใส่น้ำปลาน้อยหน่อยค่ะ/ครับ',
    swap_phrase_sauce: 'ขอใส่ซอสน้อยลงหน่อยค่ะ/ครับ', swap_phrase_chicken: 'กะเพราไก่เพิ่มเนื้อไก่หน่อยค่ะ/ครับ',
    swap_phrase_custom: 'ขอเพิ่มโปรตีนที่เลือกหน่อยค่ะ/ครับ',
    swap_estimates: 'Estimated nutrition for this dish', swap_nutrient: 'Nutrient', swap_original: 'Original', swap_modified: 'With swap',
    swap_note_fish: 'The calorie and sodium changes depend on the amount of fish sauce used.',
    swap_note_sauce: 'The calorie and sodium changes depend on the sauce and amount used.',
    swap_pad_thai: 'Ask for one tablespoon less Pad Thai sauce', swap_benefit_pad_thai: 'A smaller amount of sauce can reduce sodium, carbs and calories.',
    swap_phrase_pad_thai: 'ผัดไทยขอซอสน้อยลงประมาณหนึ่งช้อนโต๊ะค่ะ/ครับ',
    swap_note_pad_thai: 'Estimate assumes 1 tbsp less sauce, using Thai Kitchen Pad Thai Sauce as a reference. Restaurant recipes vary.',
    swap_note_chicken: 'Estimate assumes 40 g of extra cooked chicken breast, with the rest of the dish unchanged.',
    swap_note_custom: 'Enter the estimated calories and grams for the whole modified dish.',
    swap_log_original: 'Log original', swap_log_modified: 'Log with swap',
    macro_all: 'All macros', meal_date: 'Meal date',
    macro_week: 'Macros over 7 days', macro_logged: 'Logged', macro_target: 'Current target',
    macro_goal: '{n} g/day', macro_empty: 'No meals logged', macro_grams: '{n} g',
    today: 'Today', log: 'Log', diary: 'Diary', trends: 'Trends', settings: 'Settings',
    log_meal: 'Log a meal', morning: 'Good morning', afternoon: 'Good afternoon', evening: 'Good evening',
    your_score: 'Your Gindee score.', no_score: 'No meals yet today.',
    v_good: 'A solid day so far. Keep the next meal light and green.',
    v_mod: 'Steady. A lighter, protein-forward meal would lift this.',
    v_care: 'Let\u2019s ease up for the rest of today.',
    v_none: 'Scan or search your first meal and Gindee will score your day.',
    kcal_left: 'kcal left', kcal_over: 'kcal over', eaten: 'eaten', protein: 'Protein', carbs: 'Carbs', fat: 'Fat',
    day_streak: 'day streak', streak_tip: '{n}-day logging streak',
    good: 'Good', moderate: 'Moderate', needs_care: 'Needs care',
    scan_meal: 'Scan a meal', search_dish: 'Search Thai dishes', log_weight: 'Log weight',
    energy: 'Today\u2019s energy', against_budget: 'Against a {n} kcal target', filling: 'How the day is filling up',
    room_left: 'Room left', over: 'Over', on_track: 'On track',
   
   
    meals_today: 'Today\u2019s meals', open_diary: 'Open diary', open_history: 'History', weight: 'Weight', to_goal: '{p}% to goal',
    no_weight: 'Log your weight to see your trend.', insight: 'Insight',
    in_first: 'Log your first meal to unlock personalised insights for today.',
    in_over: 'You\u2019re {n} kcal over today\u2019s target. A walk and a light, vegetable-heavy dinner will balance things out.',
    in_protein: 'Protein is behind ({p} of {t} g). Grilled chicken, fish, eggs or tofu would close the gap.',
    in_fat: 'Fat makes up {p}% of today\u2019s energy. Try steamed, grilled or soup dishes like tom yum next.',
    in_sodium: 'You have a low-sodium goal. Go easy on fish sauce and soy sauce, and skip the soup broth where you can.',
    in_good: 'Nicely balanced so far: protein on track and {n} kcal still available.',
    wellness_title: 'Daily wellness check-in', wellness_sub: 'Log water, supplements taken and known added MSG for today.',
    water_question: 'How many cups of water did you drink today?', water_cup_note: 'One cup is estimated as 240 mL; cup sizes vary.',
    water_cups: 'Cups today', water_total: 'Estimated total: {ml} mL', save_intake: 'Save today’s intake',
    msg_question: 'Added MSG today (self-reported)', msg_note: 'Enter a known amount in milligrams. Restaurant amounts cannot be reliably estimated from a photo.', msg_mg: 'MSG (mg)',
    supplements_title: 'Supplements taken today', supplement_name: 'Supplement name', supplement_dose: 'Dose (optional)', supplement_add: 'Log taken', supplements_empty: 'No supplements logged today.', supplement_safety_title: 'Supplement safety',
    supplement_notice: 'Food logs cannot determine supplement needs. Only take supplements recommended for you; check with a clinician or pharmacist before starting one.',
    activity_recommendation: 'A small next step', activity_walk: 'No activity logged yet. If comfortable and safe for you, try an easy 10–20 minute walk.',
    activity_some: 'You have logged {n} minutes. Add a gentle movement break if you feel up to it.', activity_recovery: 'You have logged {n} minutes. A cool-down, gentle stretching or rest may suit you now.', activity_safety: 'General guidance only. Follow your clinician’s advice and stop if you feel unwell.',
    point_shoot: 'Point, shoot, logged.', scan_sub: 'Gindee reads the plate, names the dish in Thai, and turns it into one score.',
    tap_photo: 'Choose how to add your meal photo', drop_here: 'or drop an image here', capture: 'Take photo', upload_photo: 'Upload photo',
    camera_permission: 'Allow camera access to take a photo of your meal.', camera_starting: 'Opening camera…', camera_unavailable: 'Camera access is unavailable. Check browser permission or upload a photo instead.', camera_denied: 'Camera access was denied. Allow it in your browser settings, or upload a photo instead.', camera_secure: 'Camera access requires a secure page. Open Gindee using HTTPS, or upload a photo instead.', capture_photo: 'Capture photo',
    scan_off: 'Photo scanning isn\u2019t configured on this server. Search the Thai food table instead.',
    or_search: 'Search the Thai food table', search_ph: 'e.g. pad thai, ส้มตำ, khao man gai',
    popular: 'Common Thai dishes', per100: 'per 100 g', no_results: 'No dishes match. Add it manually below.',
    add_custom: 'Add a custom item', analyzing: 'Analyzing your meal\u2026', analyzing_sub: 'Identifying dishes and estimating portions.',
    detected: 'Detected', confidence: '{c} confidence', conf_low: 'Low', conf_medium: 'Medium', conf_high: 'High',
    your_plate: 'Your plate', plate_sub: 'Adjust each portion. Totals update live.', catalog_unmatched: 'We couldn’t confidently match this item to the Thai dish catalog. Check its name, remove it, or add the correct dish before logging.', total: 'Total',
    log_as: 'Log as', breakfast: 'Breakfast', lunch: 'Lunch', dinner: 'Dinner', snack: 'Snack',
    save_meal: 'Log meal', scan_again: 'Start over', add_more: 'Add another dish', remove: 'Remove',
    src_table: 'Thai food table', src_ai: 'AI estimate', src_manual: 'Manual',
    not_food: 'That doesn\u2019t look like food. Try another photo, or search instead.',
    scan_failed: 'Couldn\u2019t read that photo. Try again or search instead.',
    disclaimer: 'Estimates only, not medical or dietary advice.',
    meal_logged: 'Meal logged', meal_removed: 'Meal removed', empty_plate: 'Your plate is empty. Add a dish to continue.',
    gindee_score: 'Gindee score',
    t_high_protein: 'High protein', t_high_fat: 'High fat', t_carb_heavy: 'Carb heavy', t_large_portion: 'Large portion', t_light: 'Light',
    meals_logged: '{n} meals logged', of_kcal: '{a} of {b} kcal', add_a_meal: 'Add a meal', daily_totals: 'Daily totals',
    score: 'Score', today_reads: 'Today reads {s}.', prev_day: 'Previous day', next_day: 'Next day', jump_today: 'Today',
    history: 'History', history_title: 'Your days at a glance', history_sub: 'See how your days add up, then tap any day to open its meals and exercise.',
    tap_day: 'Tap a bar to open that day below.', selected_day: 'Selected day', body: 'Weight & nutrition',
    trends_title: 'Your trends', trends_sub: 'Calories against your target, and where your weight is heading.',
    d7: '7 days', d30: '30 days', avg_intake: 'Average intake', avg_score: 'Average score', days_logged: 'Days logged',
    calories: 'Calories', target: 'Target', target_line: 'Daily target line', no_history: 'Log a few days of meals to see your trend.',
    macros_avg: 'Average macros', of_energy: 'of energy on logged days',
    weight_trend: 'Weight trend', goal: 'Goal', start: 'Start', current: 'Current', change: 'Change',
    recent: 'Recent entries', weight_logged: 'Weight logged', save_entry: 'Save entry', cancel: 'Cancel',
    last_entry: 'Last entry was {w} kg', set_goal_w: 'Set goal weight', goal_weight: 'Goal weight', save: 'Save',
    plan: 'Plan', plan_title: 'Plan your week', plan_sub: 'Line up meals for the days ahead and see the deficit before you eat it.',
    auto_plan: 'Auto-plan empty days', reshuffle: 'Shuffle this day', add_to_plan: 'Add to plan', plan_added: 'Added to plan', plan_removed: 'Removed from plan',
    planned_avg: 'planned kcal / day', avg_target: 'avg target', week_deficit: 'kcal deficit vs maintenance', week_surplus: 'kcal surplus vs maintenance',
    projected: 'projected change', projected_note: 'Projection uses about 7,700 kcal per kg and only counts planned days. Real results vary with water, activity and accuracy of portions.',
    nothing_planned: 'Nothing planned', plan_empty_cta: 'Tap Auto-plan to fill the week with Thai dishes sized to your target, then swap anything you like.',
    st_on_target: 'On target', st_over: 'Over target', st_under: 'Under target', st_below_floor: 'Below safety floor', st_empty: 'Empty',
    vs_maint: 'vs maintenance', day_target: 'Day target', edit_target: 'Edit target', reset_default: 'Reset to default',
    target_range: 'Safe range for you: {a}–{b} kcal. Below {a} would be more than 500 kcal under maintenance or under your safety floor.',
    deficit_day: '{n} kcal deficit', surplus_day: '{n} kcal surplus', prev_week: 'Previous week', next_week: 'Next week',
    log_planned: 'Log as eaten', planned_logged: 'Logged from plan', up_next: 'Planned for today', from_plan: 'From your plan',
    plan_floor_warn: 'This day is planned below your safety floor of {n} kcal. Add a meal or a snack.',
    generated: 'Planned {n} days', how_much: 'Portion', pick_dish: 'Pick a dish', week_of: 'Week of {d}', planned_days: '{n} of {t} days planned',
    exercise: 'Exercise', log_exercise: 'Log exercise', exercise_today: 'Exercise today', no_exercise_today: 'No exercise logged today.',
    burned: 'burned', min: 'min', active_today: 'active today', earned_back: '{n} earned', added_budget: 'Added to food budget', to_budget: 'to budget',
    ex_title: 'Move more, eat well.', ex_sub_det: '+{e} kcal added back to today’s food budget. Gindee counts half of what you burn, because trackers usually overestimate it.',
    ex_sub_simple: 'Every bit of movement counts. Log it and your food budget grows a little.',
    ex_none: 'Log a walk, a run or a gym session and it will appear here.',
    this_week: 'Active minutes', week_goal: 'Weekly activity goal', week_goal_sub: 'WHO recommends at least 150 minutes of moderate activity a week.',
    active_days: 'active days', week_min: 'min this week', week_kcal: 'kcal this week', recent_ex: 'Recent activity',
    activity: 'Activity', a_walk: 'Walk', a_run: 'Run', a_cycle: 'Cycle', a_swim: 'Swim', a_strength: 'Strength', a_yoga: 'Yoga', a_hiit: 'HIIT',
    a_football: 'Football', a_badminton: 'Badminton', a_muay_thai: 'Muay Thai', a_other: 'Other',
    duration: 'Duration', distance: 'Distance (optional)', intensity: 'Intensity', i_light: 'Light', i_moderate: 'Moderate', i_hard: 'Hard',
    when: 'When', ex_name: 'Note (optional)', ex_name_ph: 'e.g. Lumpini loop', est_burn: 'Estimated burn', from_device: 'Calories from my watch (optional)',
    est_note: 'Estimate based on your weight and the activity’s intensity.', save_ex: 'Save activity', ex_saved: 'Activity logged', ex_removed: 'Activity removed',
    src_strava: 'Strava', src_apple_health: 'Apple Health', src_health_connect: 'Health Connect', src_manual_ex: 'Manual',
    connections: 'Connected apps', connections_sub: 'Sync workouts automatically instead of logging them by hand.',
    coming_soon: 'Coming soon', connect: 'Connect',
    c_strava: 'Import runs, rides and workouts with their calories.', c_apple_health: 'Steps and active energy from your iPhone and Apple Watch.',
    c_health_connect: 'Steps and workouts from Android and Wear OS devices.',
    nationality: 'Nationality', select_nat: 'Select nationality', age_label: 'Age',
    profile: 'Profile', edit_profile: 'Edit profile', display: 'Display mode', display_sub: 'Applies across every screen',
    simple: 'Simple', detailed: 'Detailed',
    simple_desc: 'Simple hides calories and grams, showing only scores, rings and colour. Good for anyone who finds tracking stressful.',
    detailed_desc: 'Detailed shows full calories, grams and macro targets.',
    language: 'Language', theme: 'Appearance', system: 'System', light: 'Light', dark: 'Dark',
    conditions: 'Dietary and health conditions', conditions_sub: 'Gindee tailors insights to these',
    c_vegetarian: 'Vegetarian', c_halal: 'Halal', c_no_pork: 'No pork', c_low_sodium: 'Low sodium',
    c_diabetes_friendly: 'Diabetes-friendly', c_kidney_friendly: 'Kidney-friendly', c_allergies: 'Allergies',
    c_high_protein: 'High protein', c_low_sugar: 'Low sugar',
    describe_title: 'Describe your meal', describe_sub: 'Type what you ate in Thai or English and Gindee will estimate it.',
    describe_ph: 'e.g. chicken rice and a Thai iced tea', describe_btn: 'Estimate', est_with_ai: 'Estimate \u201c{q}\u201d with AI',
    from_text: 'From your description', analyzing_text: 'Reading your description and estimating portions.',
    not_food_text: 'Couldn\u2019t find a food in that. Try e.g. \u201cpad kra pao with rice\u201d.',
    coach_title: 'Healthier swaps & tips', coach_sub: 'Ideas for this plate, tuned to your goal and diet settings.', coach_btn: 'Get tips',
    coach_failed: 'Couldn\u2019t get tips right now. Try again.', swaps: 'Swaps', with_swaps: 'With these swaps: ~{a} kcal (was {b})',
    next_meal: 'Next meal', one_tip: 'One thing to try', sodium: 'Sodium', fibre: 'Fibre', ai_est: 'AI estimate, not medical advice',
    lvl_low: 'low', lvl_moderate: 'moderate', lvl_high: 'high', refresh_tips: 'Refresh tips',
    buddy_tag: 'Your buddy', score_short: 'score',
    m_smiling: 'Smiling', m_worried: 'Overflowing',
    bud_content: 'A few grains to start.', bud_smiling: 'My bowl is filling up!',
    bud_worried: 'My rice bowl is overflowing today.',
    bud_sleepy: 'Good morning\u2026 I\u2019m still sleepy. Breakfast would wake me up!',
    bud_hungry: 'My tummy is rumbling! Log your first meal and I\u2019ll perk up.',
    bud_happy: 'Yum! {n} meals logged and I\u2019m feeling great. Keep it up!',
    bud_okay: '{n} meals so far. Not bad! A colourful, protein-rich next meal would make me happier.',
    bud_sluggish: 'I feel a bit heavy\u2026 something light with veggies next would help.',
    bud_stuffed: 'Phew, I\u2019m stuffed! Let\u2019s keep it light for the rest of today.',
    bud_active: 'And I feel strong after that workout! \ud83d\udcaa',
    no_meals_yet: 'No meals yet today', cheered_you: 'cheered you on',
    need_protein: '~{n} g more protein today', ideas_tap: 'Ideas from the Thai table, tap to log:',
    high_fat: 'Fat is above today\u2019s goal ({a} of {b} g). Keep the next meal lighter on oil and coconut milk.',
    high_carbs: 'Carbs are above today\u2019s goal ({a} of {b} g). Try half rice or more vegetables next.',
    nutrients_ok: 'Nutrients on track so far.', protein_goal: 'Protein goal', protein_goal_sub: 'Set your own daily protein goal, or leave empty for the default from your calorie target.',
    use_default: 'Use default', g_per_day: 'g / day', protein_saved: 'Protein goal saved', custom_tag: 'custom',
    circle: 'Circle', circle_title: 'Friends & family', circle_sub: 'Share streaks, buddies and meals, and cheer each other on. Calories, weight and health settings stay private.',
    circle_create: 'Start a circle', circle_create_sub: 'Make a circle and invite family or friends with a code.', circle_name: 'Circle name', circle_name_ph: 'e.g. Family',
    circle_join: 'Join a circle', circle_join_sub: 'Got a code from someone? Enter it here.', invite_code: 'Invite code', join: 'Join', create: 'Create',
    invite_title: 'Invite people', invite_sub: 'Share this code. Anyone with it can join, so only send it to people you trust.', copy: 'Copy', copied: 'Code copied',
    members: 'Members', you: 'You', meals_hidden: 'Meals hidden', active_min: '{n} min active', cheer: 'Cheer', cheer_sent: 'Cheer sent',
    share_meals: 'Share my meals and photos', share_meals_sub: 'Members see what you ate today (names only, never calories).', leave_circle: 'Leave circle',
    leave_q: 'Leave this circle? You can rejoin later with the code.', code_not_found: 'No circle found with that code.', already_in: 'You\u2019re already in a circle. Leave it first.',
    circle_full: 'That circle is full.', streak_board: 'Streak board',
    m_sleepy: 'Sleepy', m_hungry: 'Hungry', m_happy: 'Happy', m_okay: 'Okay', m_sluggish: 'Sluggish', m_stuffed: 'Stuffed',
    lv: 'Lv {n}', xp_to_next: '{a} / {b} XP', quests_title: 'Today’s quests', quests_sub: 'New quests every day. Finish them for bonus XP.',
    q_breakfast: 'Log a breakfast', q_veggie: 'Eat a veggie-forward dish', q_protein: 'Reach 80% of your protein goal', q_move: 'Move for 20 minutes',
    q_balanced: 'Log a meal scoring 75+', q_three_meals: 'Log 3 meals', q_new_dish: 'Try a dish you haven’t had in 2 weeks', q_weigh: 'Log your weight',
    buddy_page: 'Buddy', buddy_title: 'Your buddy', buddy_sub: 'Earn XP by logging, eating balanced meals and moving. Level up to unlock new looks.',
    styles: 'Looks', badges: 'Badges', badge_progress: '{a} / {b}', locked: 'Locked', equipped: 'Wearing', wear: 'Wear',
    need_level: 'Reach level {n}', need_badge: 'Earn “{b}”', need_premium: 'Premium',
    s_classic: 'Classic', s_bowl: 'Jade bowl', s_chef: 'Chef hat', s_shades: 'Cool shades', s_crown: 'Streak crown', s_gold: 'Golden bowl', s_sakura: 'Sakura bowl',
    b_first_meal: 'First bite', b_streak_3: '3-day streak', b_streak_7: 'Week warrior', b_streak_30: 'Month master', b_explorer_10: 'Thai food explorer',
    b_balanced_10: 'Balance pro', b_mover_5: 'On the move', b_early_bird_5: 'Early bird', b_circle: 'Better together', b_cheerleader_5: 'Cheerleader', b_level_5: 'Level 5',
    xp_how: 'How to earn XP: 10 per meal (up to 4 a day), +5 for a balanced meal, 10–20 for exercise, 5 for a weigh-in, +10 for logging 2+ meals in a day, and quest bonuses.',
    pf_looks: 'Exclusive buddy looks', pf_looks_sub: 'Golden bowl and Sakura bowl for your buddy.',
    premium: 'Premium', go_premium: 'Go Premium', premium_title: 'Gindee Premium', premium_sub: 'For people who want to go deeper: micronutrients, daily nudges and a full report.',
    pf_micros: 'Micronutrient check', pf_micros_sub: 'AI estimate of sodium, sugar, fibre, iron, magnesium, calcium, potassium and vitamins A and C, against daily reference values.',
    pf_nudges: 'Daily nutrient nudges', pf_nudges_sub: 'See what protein you still need today, with Thai dishes that fit your diet. Set your own protein goal.',
    pf_report: 'Deep report', pf_report_sub: '7 or 30 days: averages vs targets, consistency, weekday patterns, top dishes, best and toughest meals.',
    demo_tag: 'Demo', demo_tip: 'Demo mode: without an AI key, scans, tips and micronutrients use sample answers.',
    demo_title: 'Demo mode', demo_sub: 'Load a ready-made profile with two weeks of meals, exercise and weight, a meal plan, Premium and a family circle, so you can try every screen.',
    demo_load: 'Load demo data', demo_confirm: 'This replaces your current data with the demo profile. Continue?', demo_loaded: 'Demo profile loaded',
    demo_skip: 'Just looking? Load the demo profile', ai_demo_note: 'No AI key is set, so AI features give sample answers.', ai_real_note: 'Real AI is connected.',
    allergies: 'Food allergies', allergies_sub: 'Gindee warns you when a meal may contain these and hides them from suggestions.',
    al_peanut: 'Peanuts', al_tree_nut: 'Tree nuts', al_shellfish: 'Shellfish', al_fish: 'Fish (incl. fish sauce)', al_egg: 'Egg', al_milk: 'Milk',
    al_soy: 'Soy', al_wheat: 'Wheat / gluten', al_sesame: 'Sesame', allergy_other: 'Other (comma-separated)', allergy_other_ph: 'e.g. coconut, mango',
    allergy_alert: 'May contain {list}, which you listed as an allergy. Typical recipe only: always check with the vendor.',
    may_contain: 'May contain: {list}', allergies_saved: 'Allergies saved',
    plates_title: 'Today\u2019s plates', plates_sub: 'Meal photos shared by your circle today. Tap one to see it bigger.',
    no_photos: 'No meal photos yet today. Scan a meal to share yours.', photo_meal: '{name} \u00b7 {dish}',
    fs_title: 'Food Search', fs_sub: 'Find foods for the rest of today that fit your calories, protein, diet and allergies, sorted by nutrition.',
    fs_ph: 'e.g. high-protein lunch, 7-Eleven snack, noodles', fs_btn: 'Find foods', fs_left: 'About {k} kcal and {p} g protein left today',
    fs_online: 'Searched the web', fs_table: 'From the Thai food table', fs_hidden: '{n} hidden because of your allergies',
    fs_none: 'Nothing found. Try a different search.', fs_fits: 'Fits today', fs_over: 'Over today\u2019s budget', fs_add: 'Add to plate',
    fs_source: 'Source', fs_locked: 'Food Search is Premium: search online for foods that fit what you still need today, sorted by nutrition.',
    fs_failed: 'Search failed. Try again.', cat_all: 'All', cat_high_protein: 'High protein', cat_light: 'Light', cat_low_carb: 'Low carb',
    cat_low_sodium: 'Low sodium', cat_balanced: 'Balanced',
    pf_search: 'Food Search', pf_search_sub: 'Search online for foods that fit your calories, protein, diet and allergies for the rest of today, sorted by nutrition.',
    per_month: '/ month', start_premium: 'Start Premium', demo_note: 'Demo: no payment is taken. Connect a payment provider before launch.',
    premium_active: 'Premium is active', premium_since: 'Since {d}', open_report: 'Open report', cancel_premium: 'Cancel Premium', premium_on: 'Welcome to Premium!',
    premium_off: 'Premium cancelled', locked_nudges: 'Nutrient nudges are Premium: see what protein you still need today, with Thai dish ideas.', see_premium: 'See Premium',
    report: 'Report', report_title: 'Your deep report', report_sub: 'How your eating adds up over time.', avg_kcal: 'Avg calories', vs_target: 'target {n}',
    avg_protein: 'Avg protein', findings: 'What stands out', daily_kcal: 'Daily calories', macro_split: 'Energy split', by_weekday: 'By weekday',
    top_dishes: 'Most logged', best_meals: 'Best meals', toughest_meals: 'Toughest meals', print: 'Print',
    f_weekend_more: 'You eat about {n} kcal more on weekend days.', f_weekend_less: 'You eat about {n} kcal less on weekend days.',
    f_protein_days: 'Protein goal met on {a} of {b} logged days.', f_target_days: 'Calories within your target range on {a} of {b} logged days.',
    f_fat_high: 'Fat makes up {n}% of your energy (aim for 35% or less).', f_top_dish: 'Most logged dish: {name} ({n}\u00d7).',
    micros: 'Micronutrients', micros_sub: 'AI estimate from the dishes you logged, average per logged day. Rough estimates, not medical advice.',
    micros_btn: 'Estimate micronutrients', micros_failed: 'Couldn\u2019t estimate right now. Try again.', micros_none: 'Log some meals first.', micros_off: 'Needs the AI key on this server.',
    n_sodium_mg: 'Sodium', n_sugar_g: 'Sugar', n_fibre_g: 'Fibre', n_iron_mg: 'Iron', n_magnesium_mg: 'Magnesium', n_calcium_mg: 'Calcium',
    n_potassium_mg: 'Potassium', n_vitamin_c_mg: 'Vitamin C', n_vitamin_a_ug: 'Vitamin A', limit_of: 'limit {r}', target_of: 'aim {r}',
    st_ok: 'OK', st_low: 'Low', st_high: 'High', from_src: 'mostly from {s}', no_data: 'No meals logged in this period yet.',
    your_targets: 'Your targets', maintenance: 'Maintenance', safety_floor: 'Safety floor', daily_target: 'Daily target',
    targets_note: 'Targets never go below the safety floor or more than 500 kcal under maintenance.',
    privacy: 'Privacy', delete_all: 'Delete all my data', delete_all_q: 'Delete everything?',
    delete_all_sub: 'This permanently removes your profile, meals, weights and exercise from this server. It cannot be undone.',
    delete_forever: 'Delete forever', deleted: 'All data deleted',
    welcome: 'Welcome to Gindee', welcome_sub: 'Eat well, the Thai way. Tell us a little about you so we can set a safe daily target.',
    name: 'What should we call you?', sex: 'Sex', female: 'Female', male: 'Male', other: 'Prefer not to say',
    age: 'Age', height: 'Height', activity_lvl: 'Activity level',
    sedentary: 'Mostly sitting', lightly: 'Lightly active', moderate_a: 'Moderately active', active_a: 'Very active',
    your_goal: 'Your goal', lose: 'Lose', maintain: 'Maintain', gain: 'Gain', goal_w_opt: 'Goal weight (optional)',
    get_started: 'Get started', save_profile: 'Save profile', profile_saved: 'Profile saved',
    targets_set: 'Your daily target is {n} kcal',
    err_generic: 'Something went wrong. Please try again.', err_net: 'Can\u2019t reach Gindee. Check your connection.',
    err_range: 'Please check the highlighted values.', close: 'Close', kg: 'kg', cm: 'cm', yrs: 'years',
    grams: 'g', item_name: 'Dish name', kcal: 'kcal', add: 'Add', added: 'Added to plate',
    foot: 'Gindee \u00b7 กินดี \u00b7 Nutrition values are estimates, not medical or dietary advice.',
    since_start: '{d} kg since you started', kg_to_goal: '{d} kg to your goal', trending: 'Trending {dir}', down: 'down', up: 'up',
    of_target: 'of target'
  },
  th: {
    auth_title: 'ยินดีต้อนรับสู่ Gindee', auth_sub: 'เข้าสู่ระบบเพื่อบันทึกมื้ออาหารและความคืบหน้าไว้ใช้ได้ทุกอุปกรณ์',
    auth_username: 'ชื่อผู้ใช้', auth_password: 'รหัสผ่าน', auth_signin: 'เข้าสู่ระบบ', auth_create: 'สร้างบัญชี',
    auth_new: 'ยังไม่เคยใช้ Gindee?', auth_have: 'มีบัญชีแล้ว?', auth_switch_create: 'สร้างบัญชี',
    auth_switch_login: 'เข้าสู่ระบบ', auth_or: 'หรือ', auth_line_help: 'เปิดแชต LINE ของ Gindee แล้วส่ง “Connect GinDee” บอตจะส่งลิงก์เข้าสู่ระบบแบบใช้ครั้งเดียวให้ กดลิงก์นั้นเพื่อเข้าสู่ระบบ',
    auth_line_command: 'ส่งข้อความนี้ในแชต:', auth_open_line: 'เปิดแชต LINE',
    auth_error_taken: 'มีชื่อผู้ใช้นี้แล้ว', auth_error_invalid: 'ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง',
    auth_error_password: 'รหัสผ่านต้องมีอย่างน้อย 10 ตัวอักษร',
    auth_error_limited: 'ลองเข้าสู่ระบบหลายครั้งเกินไป กรุณารอ 15 นาที', auth_password_note: 'ยังไม่สามารถรีเซ็ตรหัสผ่านได้ โปรดเก็บรหัสผ่านไว้ในที่ปลอดภัย',
    auth_signout: 'ออกจากระบบ', account: 'บัญชี',
    password_change: 'เปลี่ยนรหัสผ่าน', password_current: 'รหัสผ่านปัจจุบัน', password_new: 'รหัสผ่านใหม่', password_confirm: 'ยืนยันรหัสผ่านใหม่',
    password_mismatch: 'รหัสผ่านใหม่ไม่ตรงกัน', password_updated: 'เปลี่ยนรหัสผ่านแล้ว', password_current_invalid: 'รหัสผ่านปัจจุบันไม่ถูกต้อง',
    line_signin: 'เข้าสู่ระบบด้วย LINE', line_connected: 'เชื่อมต่อแล้ว',
    line_signin_help: 'เปิดไดอารี่อาหารสำหรับบัญชี LINE ของคุณ',
    line_connecting: 'กำลังเชื่อมต่อ LINE…', line_retry: 'เข้าสู่ระบบไม่สำเร็จ โปรดลองอีกครั้ง',
    line_link_expired: 'ลิงก์หมดอายุแล้ว ส่ง Connect GinDee ใน LINE เพื่อรับลิงก์ใหม่',
    line_signout: 'ออกจากระบบ LINE', line_connect_hint: 'ส่ง Connect GinDee ให้บอต LINE แล้วเปิดลิงก์เพื่อเข้าสู่ระบบ',
    food_swaps: 'ปรับเมนู', swap_sodium: 'ลดโซเดียม', swap_protein: 'เพิ่มโปรตีน',
    swap_fish: 'ขอใส่น้ำปลาน้อย', swap_sauce: 'ขอซอสน้อย', swap_chicken: 'ขอเพิ่มเนื้อไก่', swap_custom: 'เพิ่มแหล่งโปรตีนที่คุณกินได้',
    swap_benefit_fish: 'ยังได้รสกะเพราและพริกเหมือนเดิม การลดน้ำปลาอาจช่วยลดโซเดียม',
    swap_benefit_sauce: 'ถ้าเมนูนี้มีซอสรสเค็ม ลองขอซอสน้อยหรือขอแยกซอส',
    swap_benefit_chicken: 'ใช้ข้าวและเครื่องปรุงเท่าเดิม การเพิ่มเนื้อไก่ช่วยเพิ่มโปรตีนและพลังงาน',
    swap_benefit_custom: 'เลือกโปรตีนที่เหมาะกับคุณ แล้วกรอกสารอาหารรวมของจานที่กินจริง',
    swap_order: 'ประโยคสำหรับสั่งอาหาร', swap_phrase_fish: 'กะเพราไก่ใส่น้ำปลาน้อยหน่อยค่ะ/ครับ',
    swap_phrase_sauce: 'ขอใส่ซอสน้อยลงหน่อยค่ะ/ครับ', swap_phrase_chicken: 'กะเพราไก่เพิ่มเนื้อไก่หน่อยค่ะ/ครับ',
    swap_phrase_custom: 'ขอเพิ่มโปรตีนที่เลือกหน่อยค่ะ/ครับ',
    swap_estimates: 'โภชนาการโดยประมาณของจานนี้', swap_nutrient: 'สารอาหาร', swap_original: 'แบบเดิม', swap_modified: 'หลังปรับ',
    swap_note_fish: 'พลังงานและโซเดียมที่เปลี่ยนไปขึ้นอยู่กับปริมาณน้ำปลาที่ใช้',
    swap_note_sauce: 'พลังงานและโซเดียมที่เปลี่ยนไปขึ้นอยู่กับชนิดและปริมาณซอส',
    swap_pad_thai: 'ขอซอสผัดไทยน้อยลงหนึ่งช้อนโต๊ะ', swap_benefit_pad_thai: 'ลดซอสอาจช่วยลดโซเดียม คาร์บ และพลังงาน',
    swap_phrase_pad_thai: 'ผัดไทยขอซอสน้อยลงประมาณหนึ่งช้อนโต๊ะค่ะ/ครับ',
    swap_note_pad_thai: 'ประมาณจากซอสที่ลดลง 1 ช้อนโต๊ะ โดยอ้างอิงซอสผัดไทย Thai Kitchen แต่ละร้านอาจใช้สูตรต่างกัน',
    swap_note_chicken: 'ประมาณการจากการเพิ่มอกไก่สุก 40 กรัม โดยส่วนอื่นของจานเท่าเดิม',
    swap_note_custom: 'กรอกค่าประมาณพลังงานและสารอาหารเป็นกรัมของอาหารทั้งจานหลังปรับ',
    swap_log_original: 'บันทึกแบบเดิม', swap_log_modified: 'บันทึกหลังปรับ',
    macro_all: 'ทั้งหมด', meal_date: 'วันที่รับประทาน',
    macro_week: 'สารอาหารย้อนหลัง 7 วัน', macro_logged: 'ที่บันทึก', macro_target: 'เป้าหมายปัจจุบัน',
    macro_goal: '{n} ก./วัน', macro_empty: 'ยังไม่ได้บันทึกมื้ออาหาร', macro_grams: '{n} ก.',
    today: 'วันนี้', log: 'บันทึก', diary: 'ไดอารี่', trends: 'แนวโน้ม', settings: 'ตั้งค่า',
    log_meal: 'บันทึกมื้ออาหาร', morning: 'อรุณสวัสดิ์', afternoon: 'สวัสดีตอนบ่าย', evening: 'สวัสดีตอนเย็น',
    your_score: 'คะแนน Gindee ของคุณ', no_score: 'วันนี้ยังไม่มีมื้ออาหาร',
    v_good: 'วันนี้ไปได้ดี มื้อต่อไปเน้นผักและเบา ๆ นะ',
    v_mod: 'กำลังดี มื้อต่อไปเพิ่มโปรตีนและลดความมันจะช่วยได้',
    v_care: 'ช่วงที่เหลือของวันลองทานเบา ๆ ลงหน่อยนะ',
    v_none: 'สแกนหรือค้นหามื้อแรก แล้ว Gindee จะให้คะแนนวันนี้ของคุณ',
    kcal_left: 'kcal คงเหลือ', kcal_over: 'kcal เกิน', eaten: 'ทานแล้ว', protein: 'โปรตีน', carbs: 'คาร์บ', fat: 'ไขมัน',
    day_streak: 'วันติดต่อกัน', streak_tip: 'บันทึกติดต่อกัน {n} วัน',
    good: 'ดี', moderate: 'ปานกลาง', needs_care: 'ควรระวัง',
    scan_meal: 'สแกนอาหาร', search_dish: 'ค้นหาเมนูไทย', log_weight: 'บันทึกน้ำหนัก',
    energy: 'พลังงานวันนี้', against_budget: 'เทียบกับเป้าหมาย {n} kcal', filling: 'วันนี้ทานไปแล้วเท่าไร',
    room_left: 'ยังเหลือ', over: 'เกิน', on_track: 'ตามเป้า',
   
   
    meals_today: 'มื้ออาหารวันนี้', open_diary: 'เปิดไดอารี่', open_history: 'ประวัติ', weight: 'น้ำหนัก', to_goal: 'ถึงเป้า {p}%',
    no_weight: 'บันทึกน้ำหนักเพื่อดูแนวโน้ม', insight: 'คำแนะนำ',
    in_first: 'บันทึกมื้อแรกเพื่อรับคำแนะนำเฉพาะสำหรับวันนี้',
    in_over: 'วันนี้เกินเป้าหมาย {n} kcal ลองเดินสักหน่อยและมื้อเย็นเน้นผักนะ',
    in_protein: 'โปรตีนยังน้อย ({p} จาก {t} กรัม) ไก่ย่าง ปลา ไข่ หรือเต้าหู้ช่วยได้',
    in_fat: 'ไขมันคิดเป็น {p}% ของพลังงานวันนี้ มื้อต่อไปลองเมนูนึ่ง ย่าง หรือต้มยำ',
    in_sodium: 'คุณตั้งเป้าลดโซเดียม ระวังน้ำปลาและซีอิ๊ว และเลี่ยงการซดน้ำแกงถ้าทำได้',
    in_good: 'สมดุลดีมาก โปรตีนตามเป้า และยังเหลืออีก {n} kcal',
    wellness_title: 'บันทึกสุขภาพวันนี้', wellness_sub: 'บันทึกน้ำ อาหารเสริมที่ทาน และผงชูรสที่ทราบปริมาณ',
    water_question: 'วันนี้คุณดื่มน้ำกี่แก้ว?', water_cup_note: 'ประมาณ 240 มล. ต่อแก้ว ขนาดแก้วจริงอาจแตกต่างกัน',
    water_cups: 'จำนวนแก้ววันนี้', water_total: 'ปริมาณโดยประมาณ: {ml} มล.', save_intake: 'บันทึกข้อมูลวันนี้',
    msg_question: 'ผงชูรสที่เติมวันนี้ (บันทึกเอง)', msg_note: 'กรอกปริมาณที่ทราบเป็นมิลลิกรัม ไม่สามารถประเมินปริมาณจากรูปอาหารร้านได้อย่างแม่นยำ', msg_mg: 'ผงชูรส (มก.)',
    supplements_title: 'อาหารเสริมที่ทานวันนี้', supplement_name: 'ชื่ออาหารเสริม', supplement_dose: 'ปริมาณ (ไม่บังคับ)', supplement_add: 'บันทึกว่าทานแล้ว', supplements_empty: 'ยังไม่มีอาหารเสริมที่บันทึกวันนี้', supplement_safety_title: 'ความปลอดภัยของอาหารเสริม',
    supplement_notice: 'บันทึกอาหารไม่สามารถบอกได้ว่าคุณต้องการอาหารเสริมชนิดใด ทานตามคำแนะนำที่ได้รับ และปรึกษาแพทย์หรือเภสัชกรก่อนเริ่มชนิดใหม่',
    activity_recommendation: 'กิจกรรมถัดไป', activity_walk: 'วันนี้ยังไม่ได้บันทึกกิจกรรม หากสะดวกและปลอดภัย ลองเดินสบาย ๆ 10–20 นาที',
    activity_some: 'วันนี้บันทึกกิจกรรมแล้ว {n} นาที หากไหว ลองขยับร่างกายเบา ๆ เพิ่มอีกสักครู่', activity_recovery: 'วันนี้บันทึกกิจกรรมแล้ว {n} นาที อาจคูลดาวน์ ยืดเหยียดเบา ๆ หรือพักผ่อน', activity_safety: 'เป็นคำแนะนำทั่วไป ทำตามคำแนะนำของแพทย์และหยุดหากรู้สึกไม่สบาย',
    point_shoot: 'ถ่าย แล้วบันทึกได้เลย', scan_sub: 'Gindee อ่านจานอาหาร บอกชื่อเมนูไทย และสรุปเป็นคะแนนเดียว',
    tap_photo: 'เลือกรูปแบบการเพิ่มภาพอาหาร', drop_here: 'หรือลากรูปมาวางที่นี่', capture: 'ถ่ายรูป', upload_photo: 'อัปโหลดรูป',
    camera_permission: 'อนุญาตให้ใช้กล้องเพื่อถ่ายรูปอาหาร', camera_starting: 'กำลังเปิดกล้อง…', camera_unavailable: 'ไม่สามารถใช้กล้องได้ โปรดตรวจสอบสิทธิ์ในเบราว์เซอร์หรืออัปโหลดรูปแทน', camera_denied: 'ไม่ได้รับอนุญาตให้ใช้กล้อง โปรดอนุญาตในการตั้งค่าเบราว์เซอร์หรืออัปโหลดรูปแทน', camera_secure: 'การใช้กล้องต้องเปิดผ่านหน้าเว็บที่ปลอดภัย โปรดเปิด Gindee ผ่าน HTTPS หรืออัปโหลดรูปแทน', capture_photo: 'ถ่ายภาพ',
    scan_off: 'เซิร์ฟเวอร์นี้ยังไม่ได้ตั้งค่าการสแกนรูป ค้นหาจากตารางอาหารไทยแทนได้',
    or_search: 'ค้นหาจากตารางอาหารไทย', search_ph: 'เช่น ผัดไทย ส้มตำ ข้าวมันไก่',
    popular: 'เมนูไทยยอดนิยม', per100: 'ต่อ 100 กรัม', no_results: 'ไม่พบเมนูนี้ เพิ่มเองได้ด้านล่าง',
    add_custom: 'เพิ่มรายการเอง', analyzing: 'กำลังวิเคราะห์อาหาร\u2026', analyzing_sub: 'กำลังระบุเมนูและประมาณปริมาณ',
    detected: 'ตรวจพบ', confidence: 'ความมั่นใจ{c}', conf_low: 'ต่ำ', conf_medium: 'ปานกลาง', conf_high: 'สูง',
    your_plate: 'จานของคุณ', plate_sub: 'ปรับปริมาณแต่ละรายการ ผลรวมจะอัปเดตทันที', catalog_unmatched: 'ยังจับคู่เมนูนี้กับฐานข้อมูลอาหารไทยได้ไม่มั่นใจ โปรดตรวจชื่อ ลบรายการ หรือเพิ่มเมนูที่ถูกต้องก่อนบันทึก', total: 'รวม',
    log_as: 'บันทึกเป็น', breakfast: 'เช้า', lunch: 'กลางวัน', dinner: 'เย็น', snack: 'ของว่าง',
    save_meal: 'บันทึกมื้อ', scan_again: 'เริ่มใหม่', add_more: 'เพิ่มเมนู', remove: 'ลบ',
    src_table: 'ตารางอาหารไทย', src_ai: 'ประมาณการโดย AI', src_manual: 'กรอกเอง',
    not_food: 'รูปนี้ดูไม่เหมือนอาหาร ลองรูปอื่นหรือค้นหาแทน', scan_failed: 'อ่านรูปไม่สำเร็จ ลองใหม่หรือค้นหาแทน',
    disclaimer: 'เป็นค่าประมาณเท่านั้น ไม่ใช่คำแนะนำทางการแพทย์หรือโภชนาการ',
    meal_logged: 'บันทึกมื้อแล้ว', meal_removed: 'ลบมื้อแล้ว', empty_plate: 'จานยังว่าง เพิ่มเมนูก่อนนะ',
    gindee_score: 'คะแนน Gindee',
    t_high_protein: 'โปรตีนสูง', t_high_fat: 'ไขมันสูง', t_carb_heavy: 'คาร์บสูง', t_large_portion: 'ปริมาณมาก', t_light: 'เบา',
    meals_logged: 'บันทึกแล้ว {n} รายการ', of_kcal: '{a} จาก {b} kcal', add_a_meal: 'เพิ่มมื้ออาหาร', daily_totals: 'สรุปทั้งวัน',
    score: 'คะแนน', today_reads: 'วันนี้อยู่ในระดับ{s}', prev_day: 'วันก่อนหน้า', next_day: 'วันถัดไป', jump_today: 'วันนี้',
    history: 'ประวัติ', history_title: 'ภาพรวมแต่ละวัน', history_sub: 'ดูภาพรวมของแต่ละวัน แล้วแตะวันใดก็ได้เพื่อดูมื้ออาหารและการออกกำลังกาย',
    tap_day: 'แตะแท่งกราฟเพื่อเปิดวันนั้นด้านล่าง', selected_day: 'วันที่เลือก', body: 'น้ำหนักและโภชนาการ',
    trends_title: 'แนวโน้มของคุณ', trends_sub: 'แคลอรีเทียบกับเป้าหมาย และทิศทางน้ำหนักของคุณ',
    d7: '7 วัน', d30: '30 วัน', avg_intake: 'เฉลี่ยต่อวัน', avg_score: 'คะแนนเฉลี่ย', days_logged: 'วันที่บันทึก',
    calories: 'แคลอรี', target: 'เป้าหมาย', target_line: 'เส้นเป้าหมายรายวัน', no_history: 'บันทึกสักสองสามวันเพื่อดูแนวโน้ม',
    macros_avg: 'สารอาหารเฉลี่ย', of_energy: 'ของพลังงานในวันที่บันทึก',
    weight_trend: 'แนวโน้มน้ำหนัก', goal: 'เป้าหมาย', start: 'เริ่มต้น', current: 'ปัจจุบัน', change: 'เปลี่ยนแปลง',
    recent: 'รายการล่าสุด', weight_logged: 'บันทึกน้ำหนักแล้ว', save_entry: 'บันทึก', cancel: 'ยกเลิก',
    last_entry: 'ครั้งล่าสุด {w} กก.', set_goal_w: 'ตั้งน้ำหนักเป้าหมาย', goal_weight: 'น้ำหนักเป้าหมาย', save: 'บันทึก',
    plan: 'แผน', plan_title: 'วางแผนสัปดาห์นี้', plan_sub: 'จัดมื้ออาหารล่วงหน้า และเห็นการขาดดุลแคลอรีก่อนลงมือกิน',
    auto_plan: 'วางแผนวันที่ว่างอัตโนมัติ', reshuffle: 'สุ่มเมนูวันนี้ใหม่', add_to_plan: 'เพิ่มในแผน', plan_added: 'เพิ่มในแผนแล้ว', plan_removed: 'ลบออกจากแผนแล้ว',
    planned_avg: 'kcal ที่วางแผน / วัน', avg_target: 'เป้าหมายเฉลี่ย', week_deficit: 'kcal ขาดดุลเทียบพลังงานคงที่', week_surplus: 'kcal เกินดุลเทียบพลังงานคงที่',
    projected: 'น้ำหนักที่คาดว่าเปลี่ยน', projected_note: 'คำนวณจากประมาณ 7,700 kcal ต่อ 1 กก. และนับเฉพาะวันที่วางแผน ผลจริงขึ้นกับน้ำในร่างกาย กิจกรรม และความแม่นยำของปริมาณ',
    nothing_planned: 'ยังไม่มีแผน', plan_empty_cta: 'กด "วางแผนอัตโนมัติ" เพื่อจัดเมนูไทยให้พอดีกับเป้าหมาย แล้วปรับเปลี่ยนได้ตามใจ',
    st_on_target: 'ตามเป้า', st_over: 'เกินเป้า', st_under: 'ต่ำกว่าเป้า', st_below_floor: 'ต่ำกว่าขั้นต่ำปลอดภัย', st_empty: 'ว่าง',
    vs_maint: 'เทียบพลังงานคงที่', day_target: 'เป้าหมายของวัน', edit_target: 'แก้เป้าหมาย', reset_default: 'กลับเป็นค่าเริ่มต้น',
    target_range: 'ช่วงที่ปลอดภัยสำหรับคุณ: {a}–{b} kcal ต่ำกว่า {a} จะขาดดุลเกิน 500 kcal หรือต่ำกว่าขั้นต่ำปลอดภัย',
    deficit_day: 'ขาดดุล {n} kcal', surplus_day: 'เกินดุล {n} kcal', prev_week: 'สัปดาห์ก่อน', next_week: 'สัปดาห์ถัดไป',
    log_planned: 'บันทึกว่ากินแล้ว', planned_logged: 'บันทึกจากแผนแล้ว', up_next: 'แผนสำหรับวันนี้', from_plan: 'จากแผนของคุณ',
    plan_floor_warn: 'วันนี้วางแผนไว้ต่ำกว่าขั้นต่ำปลอดภัย {n} kcal ลองเพิ่มมื้อหรือของว่าง',
    generated: 'วางแผนแล้ว {n} วัน', how_much: 'ปริมาณ', pick_dish: 'เลือกเมนู', week_of: 'สัปดาห์ของ {d}', planned_days: 'วางแผนแล้ว {n} จาก {t} วัน',
    exercise: 'ออกกำลังกาย', log_exercise: 'บันทึกการออกกำลังกาย', exercise_today: 'ออกกำลังกายวันนี้', no_exercise_today: 'วันนี้ยังไม่ได้บันทึกการออกกำลังกาย',
    burned: 'เผาผลาญ', min: 'นาที', active_today: 'เคลื่อนไหววันนี้', earned_back: 'ได้คืน {n}', added_budget: 'เพิ่มในงบอาหาร', to_budget: 'เข้างบ',
    ex_title: 'ขยับมากขึ้น กินดีขึ้น', ex_sub_det: 'เพิ่มงบอาหารวันนี้ +{e} kcal Gindee นับเพียงครึ่งหนึ่งของที่เผาผลาญ เพราะอุปกรณ์มักประเมินสูงเกินจริง',
    ex_sub_simple: 'ทุกการขยับมีความหมาย บันทึกไว้แล้วงบอาหารจะเพิ่มขึ้นเล็กน้อย',
    ex_none: 'บันทึกการเดิน วิ่ง หรือเข้ายิม แล้วจะแสดงที่นี่',
    this_week: 'นาทีที่เคลื่อนไหว', week_goal: 'เป้าหมายรายสัปดาห์', week_goal_sub: 'WHO แนะนำให้ออกกำลังกายระดับปานกลางอย่างน้อย 150 นาทีต่อสัปดาห์',
    active_days: 'วันที่ออกกำลังกาย', week_min: 'นาทีสัปดาห์นี้', week_kcal: 'kcal สัปดาห์นี้', recent_ex: 'กิจกรรมล่าสุด',
    activity: 'กิจกรรม', a_walk: 'เดิน', a_run: 'วิ่ง', a_cycle: 'ปั่นจักรยาน', a_swim: 'ว่ายน้ำ', a_strength: 'เวทเทรนนิ่ง', a_yoga: 'โยคะ', a_hiit: 'HIIT',
    a_football: 'ฟุตบอล', a_badminton: 'แบดมินตัน', a_muay_thai: 'มวยไทย', a_other: 'อื่น ๆ',
    duration: 'ระยะเวลา', distance: 'ระยะทาง (ไม่บังคับ)', intensity: 'ความหนัก', i_light: 'เบา', i_moderate: 'ปานกลาง', i_hard: 'หนัก',
    when: 'เวลา', ex_name: 'บันทึก (ไม่บังคับ)', ex_name_ph: 'เช่น วิ่งรอบสวนลุม', est_burn: 'ประมาณการเผาผลาญ', from_device: 'แคลอรีจากนาฬิกา (ไม่บังคับ)',
    est_note: 'ประมาณจากน้ำหนักตัวและความหนักของกิจกรรม', save_ex: 'บันทึกกิจกรรม', ex_saved: 'บันทึกกิจกรรมแล้ว', ex_removed: 'ลบกิจกรรมแล้ว',
    src_strava: 'Strava', src_apple_health: 'Apple Health', src_health_connect: 'Health Connect', src_manual_ex: 'กรอกเอง',
    connections: 'แอปที่เชื่อมต่อ', connections_sub: 'ซิงก์การออกกำลังกายอัตโนมัติแทนการบันทึกเอง',
    coming_soon: 'เร็ว ๆ นี้', connect: 'เชื่อมต่อ',
    c_strava: 'นำเข้าการวิ่ง ปั่น และเวิร์กเอาต์พร้อมแคลอรี', c_apple_health: 'จำนวนก้าวและพลังงานจาก iPhone และ Apple Watch',
    c_health_connect: 'จำนวนก้าวและการออกกำลังกายจากอุปกรณ์ Android และ Wear OS',
    nationality: 'สัญชาติ', select_nat: 'เลือกสัญชาติ', age_label: 'อายุ',
    profile: 'โปรไฟล์', edit_profile: 'แก้ไขโปรไฟล์', display: 'โหมดการแสดงผล', display_sub: 'ใช้กับทุกหน้าจอ',
    simple: 'แบบง่าย', detailed: 'แบบละเอียด',
    simple_desc: 'แบบง่ายซ่อนตัวเลขแคลอรีและกรัม แสดงเพียงคะแนนและสี เหมาะกับผู้ที่รู้สึกกดดันกับการนับ',
    detailed_desc: 'แบบละเอียดแสดงแคลอรี กรัม และเป้าหมายสารอาหารทั้งหมด',
    language: 'ภาษา', theme: 'ธีม', system: 'ตามระบบ', light: 'สว่าง', dark: 'มืด',
    conditions: 'อาหารและสุขภาพ', conditions_sub: 'Gindee ปรับคำแนะนำตามข้อมูลนี้',
    c_vegetarian: 'มังสวิรัติ', c_halal: 'ฮาลาล', c_no_pork: 'ไม่ทานหมู', c_low_sodium: 'โซเดียมต่ำ',
    c_diabetes_friendly: 'เหมาะกับเบาหวาน', c_kidney_friendly: 'เหมาะกับโรคไต', c_allergies: 'แพ้อาหาร',
    c_high_protein: 'โปรตีนสูง', c_low_sugar: 'น้ำตาลต่ำ',
    describe_title: 'พิมพ์บอกว่ากินอะไร', describe_sub: 'พิมพ์เมนูเป็นภาษาไทยหรืออังกฤษ แล้ว Gindee จะประมาณให้',
    describe_ph: 'เช่น ข้าวมันไก่ 1 จาน กับชาเย็น', describe_btn: 'ประมาณค่า', est_with_ai: 'ให้ AI ประมาณ \u201c{q}\u201d',
    from_text: 'จากข้อความของคุณ', analyzing_text: 'กำลังอ่านข้อความและประมาณปริมาณ',
    not_food_text: 'ไม่พบชื่ออาหารในข้อความนี้ ลองพิมพ์ เช่น \u201cผัดกะเพราราดข้าว\u201d',
    coach_title: 'ทางเลือกที่ดีกว่าและเคล็ดลับ', coach_sub: 'ไอเดียสำหรับจานนี้ ตามเป้าหมายและข้อจำกัดอาหารของคุณ', coach_btn: 'ขอเคล็ดลับ',
    coach_failed: 'ยังขอเคล็ดลับไม่ได้ ลองใหม่อีกครั้ง', swaps: 'ทางเลือกแทน', with_swaps: 'ถ้าเปลี่ยนตามนี้: ~{a} kcal (เดิม {b})',
    next_meal: 'มื้อต่อไป', one_tip: 'ลองทำสิ่งนี้', sodium: 'โซเดียม', fibre: 'ใยอาหาร', ai_est: 'ประมาณโดย AI ไม่ใช่คำแนะนำทางการแพทย์',
    lvl_low: 'ต่ำ', lvl_moderate: 'ปานกลาง', lvl_high: 'สูง', refresh_tips: 'ขอเคล็ดลับใหม่',
    buddy_tag: 'บัดดี้ของคุณ', score_short: 'คะแนน',
    m_smiling: 'ยิ้มแย้ม', m_worried: 'ข้าวล้นชาม',
    bud_content: 'เริ่มจากข้าวไม่กี่เม็ด', bud_smiling: 'ข้าวในชามเริ่มเยอะขึ้นแล้ว!',
    bud_worried: 'วันนี้ข้าวในชามล้นแล้ว',
    bud_sleepy: 'อรุณสวัสดิ์\u2026 ยังง่วงอยู่เลย ขอมื้อเช้าหน่อยนะ!',
    bud_hungry: 'ท้องร้องแล้ว! บันทึกมื้อแรกแล้วเราจะสดชื่นขึ้น',
    bud_happy: 'อร่อย! บันทึกไปแล้ว {n} มื้อ รู้สึกดีมาก ทำต่อไปนะ!',
    bud_okay: 'วันนี้ {n} มื้อแล้ว ไม่เลว! มื้อหน้าเพิ่มผักและโปรตีนอีกนิดจะดีมาก',
    bud_sluggish: 'รู้สึกหนัก ๆ นิดหน่อย\u2026 มื้อหน้าขอเบา ๆ มีผักเยอะ ๆ นะ',
    bud_stuffed: 'อิ่มแปล้เลย! ที่เหลือของวันนี้กินเบา ๆ กันนะ',
    bud_active: 'แถมรู้สึกแข็งแรงหลังออกกำลังกายด้วย! \ud83d\udcaa',
    no_meals_yet: 'วันนี้ยังไม่มีมื้ออาหาร', cheered_you: 'ส่งกำลังใจให้คุณ',
    need_protein: 'ต้องการโปรตีนอีก ~{n} ก. วันนี้', ideas_tap: 'ไอเดียจากตารางอาหารไทย แตะเพื่อบันทึก:',
    high_fat: 'ไขมันเกินเป้าวันนี้ ({a} จาก {b} ก.) มื้อหน้าลดน้ำมันและกะทินะ',
    high_carbs: 'คาร์บเกินเป้าวันนี้ ({a} จาก {b} ก.) มื้อหน้าลองข้าวครึ่งเดียวหรือเพิ่มผัก',
    nutrients_ok: 'สารอาหารเป็นไปตามเป้าจนถึงตอนนี้', protein_goal: 'เป้าหมายโปรตีน', protein_goal_sub: 'ตั้งเป้าโปรตีนต่อวันเอง หรือเว้นว่างเพื่อใช้ค่าตามเป้าแคลอรี่',
    use_default: 'ใช้ค่าเริ่มต้น', g_per_day: 'ก. / วัน', protein_saved: 'บันทึกเป้าโปรตีนแล้ว', custom_tag: 'ตั้งเอง',
    circle: 'กลุ่ม', circle_title: 'เพื่อนและครอบครัว', circle_sub: 'แชร์สตรีค บัดดี้ และเมนูอาหาร ส่งกำลังใจให้กัน แคลอรี่ น้ำหนัก และข้อมูลสุขภาพจะไม่ถูกแชร์',
    circle_create: 'สร้างกลุ่ม', circle_create_sub: 'สร้างกลุ่มแล้วชวนครอบครัวหรือเพื่อนด้วยรหัส', circle_name: 'ชื่อกลุ่ม', circle_name_ph: 'เช่น ครอบครัว',
    circle_join: 'เข้าร่วมกลุ่ม', circle_join_sub: 'ได้รหัสมาแล้ว? ใส่ตรงนี้ได้เลย', invite_code: 'รหัสเชิญ', join: 'เข้าร่วม', create: 'สร้าง',
    invite_title: 'ชวนคนเข้ากลุ่ม', invite_sub: 'แชร์รหัสนี้ ใครมีรหัสก็เข้าได้ ส่งให้เฉพาะคนที่ไว้ใจเท่านั้น', copy: 'คัดลอก', copied: 'คัดลอกรหัสแล้ว',
    members: 'สมาชิก', you: 'คุณ', meals_hidden: 'ซ่อนเมนู', active_min: 'เคลื่อนไหว {n} นาที', cheer: 'เชียร์', cheer_sent: 'ส่งกำลังใจแล้ว',
    share_meals: 'แชร์ชื่อเมนูที่กิน', share_meals_sub: 'สมาชิกจะเห็นว่าคุณกินอะไรวันนี้ (เฉพาะชื่อเมนู ไม่แสดงแคลอรี่)', leave_circle: 'ออกจากกลุ่ม',
    leave_q: 'ออกจากกลุ่มนี้? กลับเข้ามาใหม่ได้ด้วยรหัส', code_not_found: 'ไม่พบกลุ่มจากรหัสนี้', already_in: 'คุณอยู่ในกลุ่มแล้ว ออกจากกลุ่มเดิมก่อน',
    circle_full: 'กลุ่มนี้เต็มแล้ว', streak_board: 'อันดับสตรีค',
    m_sleepy: 'ง่วง', m_hungry: 'หิว', m_happy: 'มีความสุข', m_okay: 'สบาย ๆ', m_sluggish: 'อืดอาด', m_stuffed: 'อิ่มแปล้',
    lv: 'Lv {n}', xp_to_next: '{a} / {b} XP', quests_title: 'ภารกิจวันนี้', quests_sub: 'ภารกิจใหม่ทุกวัน ทำสำเร็จรับ XP โบนัส',
    q_breakfast: 'บันทึกมื้อเช้า', q_veggie: 'กินเมนูผักเป็นหลัก', q_protein: 'ได้โปรตีน 80% ของเป้า', q_move: 'ขยับร่างกาย 20 นาที',
    q_balanced: 'บันทึกมื้อที่ได้คะแนน 75+', q_three_meals: 'บันทึก 3 มื้อ', q_new_dish: 'ลองเมนูที่ไม่ได้กินมา 2 สัปดาห์', q_weigh: 'บันทึกน้ำหนัก',
    buddy_page: 'บัดดี้', buddy_title: 'บัดดี้ของคุณ', buddy_sub: 'รับ XP จากการบันทึก กินสมดุล และออกกำลังกาย เลเวลอัปเพื่อปลดล็อกลุคใหม่',
    styles: 'ลุค', badges: 'เหรียญรางวัล', badge_progress: '{a} / {b}', locked: 'ล็อกอยู่', equipped: 'ใส่อยู่', wear: 'ใส่',
    need_level: 'ถึงเลเวล {n}', need_badge: 'ได้เหรียญ “{b}”', need_premium: 'พรีเมียม',
    s_classic: 'คลาสสิก', s_bowl: 'ชามหยก', s_chef: 'หมวกเชฟ', s_shades: 'แว่นเท่', s_crown: 'มงกุฎสตรีค', s_gold: 'ชามทอง', s_sakura: 'ชามซากุระ',
    b_first_meal: 'คำแรก', b_streak_3: 'สตรีค 3 วัน', b_streak_7: 'นักสู้ 1 สัปดาห์', b_streak_30: 'เซียน 1 เดือน', b_explorer_10: 'นักสำรวจอาหารไทย',
    b_balanced_10: 'โปรด้านสมดุล', b_mover_5: 'ขยันขยับ', b_early_bird_5: 'นกตื่นเช้า', b_circle: 'ไปด้วยกัน', b_cheerleader_5: 'กองเชียร์', b_level_5: 'เลเวล 5',
    xp_how: 'วิธีรับ XP: มื้อละ 10 (สูงสุด 4 มื้อต่อวัน) +5 ถ้ามื้อสมดุล ออกกำลังกาย 10–20 ชั่งน้ำหนัก 5 บันทึก 2 มื้อขึ้นไปในวันเดียว +10 และโบนัสภารกิจ',
    pf_looks: 'ลุคบัดดี้พิเศษ', pf_looks_sub: 'ชามทองและชามซากุระสำหรับบัดดี้ของคุณ',
    premium: 'พรีเมียม', go_premium: 'อัปเกรดพรีเมียม', premium_title: 'Gindee พรีเมียม', premium_sub: 'สำหรับคนที่อยากเจาะลึก: แร่ธาตุและวิตามิน การแจ้งเตือนรายวัน และรายงานฉบับเต็ม',
    pf_micros: 'ตรวจแร่ธาตุและวิตามิน', pf_micros_sub: 'AI ประมาณโซเดียม น้ำตาล ใยอาหาร ธาตุเหล็ก แมกนีเซียม แคลเซียม โพแทสเซียม วิตามินเอและซี เทียบค่าอ้างอิงต่อวัน',
    pf_nudges: 'แจ้งเตือนสารอาหารรายวัน', pf_nudges_sub: 'ดูว่าวันนี้ยังต้องการโปรตีนอีกเท่าไร พร้อมเมนูไทยที่เหมาะกับคุณ ตั้งเป้าโปรตีนเองได้',
    pf_report: 'รายงานเชิงลึก', pf_report_sub: '7 หรือ 30 วัน: ค่าเฉลี่ยเทียบเป้า ความสม่ำเสมอ แนวโน้มตามวัน เมนูที่กินบ่อย มื้อดีที่สุดและมื้อที่ควรปรับ',
    demo_tag: 'เดโม', demo_tip: 'โหมดเดโม: ถ้ายังไม่มีคีย์ AI การสแกน เคล็ดลับ และแร่ธาตุจะใช้คำตอบตัวอย่าง',
    demo_title: 'โหมดเดโม', demo_sub: 'โหลดโปรไฟล์ตัวอย่างที่มีมื้ออาหาร การออกกำลังกาย และน้ำหนัก 2 สัปดาห์ แผนมื้ออาหาร พรีเมียม และกลุ่มครอบครัว เพื่อลองทุกหน้าจอ',
    demo_load: 'โหลดข้อมูลเดโม', demo_confirm: 'ข้อมูลปัจจุบันจะถูกแทนที่ด้วยโปรไฟล์เดโม ดำเนินการต่อ?', demo_loaded: 'โหลดโปรไฟล์เดโมแล้ว',
    demo_skip: 'แค่อยากลองดู? โหลดโปรไฟล์เดโม', ai_demo_note: 'ยังไม่ได้ตั้งคีย์ AI ฟีเจอร์ AI จึงตอบด้วยตัวอย่าง', ai_real_note: 'เชื่อมต่อ AI จริงแล้ว',
    allergies: 'อาหารที่แพ้', allergies_sub: 'Gindee จะเตือนเมื่อมื้ออาหารอาจมีสิ่งเหล่านี้ และจะไม่แนะนำเมนูที่มี',
    al_peanut: 'ถั่วลิสง', al_tree_nut: 'ถั่วเปลือกแข็ง', al_shellfish: 'กุ้ง ปู หอย หมึก', al_fish: 'ปลา (รวมน้ำปลา)', al_egg: 'ไข่', al_milk: 'นม',
    al_soy: 'ถั่วเหลือง', al_wheat: 'ข้าวสาลี / กลูเตน', al_sesame: 'งา', allergy_other: 'อื่น ๆ (คั่นด้วยจุลภาค)', allergy_other_ph: 'เช่น มะพร้าว มะม่วง',
    allergy_alert: 'อาจมี{list} ซึ่งคุณระบุว่าแพ้ (อ้างอิงสูตรทั่วไป โปรดสอบถามร้านค้าเสมอ)',
    may_contain: 'อาจมี: {list}', allergies_saved: 'บันทึกอาหารที่แพ้แล้ว',
    plates_title: 'จานอาหารวันนี้', plates_sub: 'รูปอาหารที่สมาชิกในกลุ่มแชร์วันนี้ แตะเพื่อดูรูปใหญ่',
    no_photos: 'วันนี้ยังไม่มีรูปอาหาร สแกนมื้ออาหารเพื่อแชร์ของคุณ', photo_meal: '{name} \u00b7 {dish}',
    fs_title: 'ค้นหาอาหาร', fs_sub: 'หาอาหารสำหรับที่เหลือของวันนี้ที่เหมาะกับแคลอรี่ โปรตีน ข้อจำกัดอาหาร และอาหารที่แพ้ แยกตามโภชนาการ',
    fs_ph: 'เช่น มื้อกลางวันโปรตีนสูง ของว่างเซเว่น ก๋วยเตี๋ยว', fs_btn: 'ค้นหา', fs_left: 'วันนี้เหลือประมาณ {k} kcal และโปรตีน {p} ก.',
    fs_online: 'ค้นหาจากเว็บ', fs_table: 'จากตารางอาหารไทย', fs_hidden: 'ซ่อน {n} รายการเพราะอาหารที่คุณแพ้',
    fs_none: 'ไม่พบอาหาร ลองค้นหาคำอื่น', fs_fits: 'เหมาะกับวันนี้', fs_over: 'เกินงบวันนี้', fs_add: 'เพิ่มลงจาน',
    fs_source: 'แหล่งที่มา', fs_locked: 'ค้นหาอาหารเป็นฟีเจอร์พรีเมียม: ค้นหาอาหารออนไลน์ที่เหมาะกับสิ่งที่คุณยังต้องการวันนี้ แยกตามโภชนาการ',
    fs_failed: 'ค้นหาไม่สำเร็จ ลองใหม่อีกครั้ง', cat_all: 'ทั้งหมด', cat_high_protein: 'โปรตีนสูง', cat_light: 'เบา', cat_low_carb: 'คาร์บต่ำ',
    cat_low_sodium: 'โซเดียมต่ำ', cat_balanced: 'สมดุล',
    pf_search: 'ค้นหาอาหาร', pf_search_sub: 'ค้นหาอาหารออนไลน์ที่เหมาะกับแคลอรี่ โปรตีน ข้อจำกัดอาหาร และอาหารที่แพ้ สำหรับที่เหลือของวันนี้ แยกตามโภชนาการ',
    per_month: '/ เดือน', start_premium: 'เริ่มใช้พรีเมียม', demo_note: 'เดโม: ยังไม่มีการเก็บเงิน ต้องเชื่อมระบบชำระเงินก่อนเปิดใช้จริง',
    premium_active: 'พรีเมียมใช้งานอยู่', premium_since: 'ตั้งแต่ {d}', open_report: 'เปิดรายงาน', cancel_premium: 'ยกเลิกพรีเมียม', premium_on: 'ยินดีต้อนรับสู่พรีเมียม!',
    premium_off: 'ยกเลิกพรีเมียมแล้ว', locked_nudges: 'การแจ้งเตือนสารอาหารเป็นฟีเจอร์พรีเมียม: ดูว่าวันนี้ยังต้องการโปรตีนอีกเท่าไร พร้อมไอเดียเมนูไทย', see_premium: 'ดูพรีเมียม',
    report: 'รายงาน', report_title: 'รายงานเชิงลึกของคุณ', report_sub: 'ภาพรวมการกินของคุณตามช่วงเวลา', avg_kcal: 'แคลอรี่เฉลี่ย', vs_target: 'เป้า {n}',
    avg_protein: 'โปรตีนเฉลี่ย', findings: 'สิ่งที่น่าสังเกต', daily_kcal: 'แคลอรี่รายวัน', macro_split: 'สัดส่วนพลังงาน', by_weekday: 'ตามวันในสัปดาห์',
    top_dishes: 'กินบ่อยที่สุด', best_meals: 'มื้อที่ดีที่สุด', toughest_meals: 'มื้อที่ควรปรับ', print: 'พิมพ์',
    f_weekend_more: 'วันหยุดคุณกินมากกว่าวันธรรมดาประมาณ {n} kcal', f_weekend_less: 'วันหยุดคุณกินน้อยกว่าวันธรรมดาประมาณ {n} kcal',
    f_protein_days: 'ได้โปรตีนตามเป้า {a} จาก {b} วันที่บันทึก', f_target_days: 'แคลอรี่อยู่ในช่วงเป้า {a} จาก {b} วันที่บันทึก',
    f_fat_high: 'ไขมันคิดเป็น {n}% ของพลังงาน (ควรไม่เกิน 35%)', f_top_dish: 'เมนูที่บันทึกบ่อยที่สุด: {name} ({n} ครั้ง)',
    micros: 'แร่ธาตุและวิตามิน', micros_sub: 'AI ประมาณจากเมนูที่บันทึก เฉลี่ยต่อวันที่บันทึก เป็นค่าประมาณ ไม่ใช่คำแนะนำทางการแพทย์',
    micros_btn: 'ประมาณแร่ธาตุและวิตามิน', micros_failed: 'ยังประมาณไม่ได้ ลองใหม่อีกครั้ง', micros_none: 'บันทึกมื้ออาหารก่อนนะ', micros_off: 'ต้องตั้งค่า AI บนเซิร์ฟเวอร์ก่อน',
    n_sodium_mg: 'โซเดียม', n_sugar_g: 'น้ำตาล', n_fibre_g: 'ใยอาหาร', n_iron_mg: 'ธาตุเหล็ก', n_magnesium_mg: 'แมกนีเซียม', n_calcium_mg: 'แคลเซียม',
    n_potassium_mg: 'โพแทสเซียม', n_vitamin_c_mg: 'วิตามินซี', n_vitamin_a_ug: 'วิตามินเอ', limit_of: 'ไม่เกิน {r}', target_of: 'ควรได้ {r}',
    st_ok: 'พอดี', st_low: 'ต่ำ', st_high: 'สูง', from_src: 'ส่วนใหญ่จาก {s}', no_data: 'ยังไม่มีมื้ออาหารในช่วงนี้',
    your_targets: 'เป้าหมายของคุณ', maintenance: 'พลังงานคงที่', safety_floor: 'ขั้นต่ำปลอดภัย', daily_target: 'เป้าหมายรายวัน',
    targets_note: 'เป้าหมายจะไม่ต่ำกว่าขั้นต่ำปลอดภัย และไม่ต่ำกว่าพลังงานคงที่เกิน 500 kcal',
    privacy: 'ความเป็นส่วนตัว', delete_all: 'ลบข้อมูลทั้งหมด', delete_all_q: 'ลบข้อมูลทั้งหมด?',
    delete_all_sub: 'การลบจะนำโปรไฟล์ มื้ออาหาร น้ำหนัก และการออกกำลังกายทั้งหมดออกจากเซิร์ฟเวอร์ถาวร และกู้คืนไม่ได้',
    delete_forever: 'ลบถาวร', deleted: 'ลบข้อมูลทั้งหมดแล้ว',
    welcome: 'ยินดีต้อนรับสู่ Gindee', welcome_sub: 'กินดีแบบไทย ๆ บอกข้อมูลเล็กน้อยเพื่อให้เราตั้งเป้าหมายที่ปลอดภัยให้คุณ',
    name: 'ให้เราเรียกคุณว่าอะไร', sex: 'เพศ', female: 'หญิง', male: 'ชาย', other: 'ไม่ระบุ',
    age: 'อายุ', height: 'ส่วนสูง', activity_lvl: 'ระดับกิจกรรม',
    sedentary: 'นั่งเป็นส่วนใหญ่', lightly: 'ขยับเล็กน้อย', moderate_a: 'ปานกลาง', active_a: 'ออกกำลังกายมาก',
    your_goal: 'เป้าหมายของคุณ', lose: 'ลด', maintain: 'คงที่', gain: 'เพิ่ม', goal_w_opt: 'น้ำหนักเป้าหมาย (ไม่บังคับ)',
    get_started: 'เริ่มต้นใช้งาน', save_profile: 'บันทึกโปรไฟล์', profile_saved: 'บันทึกโปรไฟล์แล้ว',
    targets_set: 'เป้าหมายรายวันของคุณคือ {n} kcal',
    err_generic: 'เกิดข้อผิดพลาด กรุณาลองใหม่', err_net: 'เชื่อมต่อ Gindee ไม่ได้ ตรวจสอบอินเทอร์เน็ต',
    err_range: 'กรุณาตรวจสอบค่าที่ไฮไลต์', close: 'ปิด', kg: 'กก.', cm: 'ซม.', yrs: 'ปี',
    grams: 'ก.', item_name: 'ชื่อเมนู', kcal: 'kcal', add: 'เพิ่ม', added: 'เพิ่มลงจานแล้ว',
    foot: 'Gindee \u00b7 กินดี \u00b7 ค่าโภชนาการเป็นค่าประมาณ ไม่ใช่คำแนะนำทางการแพทย์หรือโภชนาการ',
    since_start: '{d} กก. นับจากเริ่มต้น', kg_to_goal: 'อีก {d} กก. ถึงเป้าหมาย', trending: 'แนวโน้ม{dir}', down: 'ลดลง', up: 'เพิ่มขึ้น',
    of_target: 'ของเป้าหมาย'
  }
};
function t(k, vars) {
  var s = (T[S.lang] && T[S.lang][k]) || T.en[k] || k;
  if (vars) for (var v in vars) s = s.split('{' + v + '}').join(vars[v]);
  return s;
}

/* ------------------------------------------------------------------ *
 * Helpers
 * ------------------------------------------------------------------ */
function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
    return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
  });
}
function nf(n) { return Math.round(n || 0).toLocaleString(S.lang === 'th' ? 'th-TH' : 'en-US'); }
function f1(n) { return (Math.round((n || 0) * 10) / 10).toFixed(1); }
function bc(s) { return s == null ? 'var(--ink3)' : s >= 70 ? 'var(--good)' : s >= 40 ? 'var(--mod)' : 'var(--care)'; }
function bk(s) { return s == null ? '' : s >= 70 ? 'good' : s >= 40 ? 'mod' : 'care'; }
function bl(s) { return s == null ? '\u2014' : s >= 70 ? t('good') : s >= 40 ? t('moderate') : t('needs_care'); }
function det() { return !S.me || S.me.prefs.display_mode !== 'simple'; }
function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
function dishName(e) { return S.lang === 'th' ? (e.name_th || e.name_en) : (e.name_en || e.name_th); }
function dishAlt(e) { var a = S.lang === 'th' ? e.name_en : e.name_th; return a && a !== dishName(e) ? a : ''; }
function guessSlot() { var h = nowParts().hour; return h >= 4 && h < 11 ? 'breakfast' : h < 15 && h >= 11 ? 'lunch' : h >= 17 && h < 22 ? 'dinner' : 'snack'; }
/* Wall-clock parts in the user's day timezone (server decides what "today" is). */
function tzName() { return (S.me && S.me.tz) || undefined; }
function nowParts() {
  var d = new Date();
  try {
    var p = {}; new Intl.DateTimeFormat('en-CA', { timeZone: tzName(), year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
      .formatToParts(d).forEach(function (x) { p[x.type] = x.value; });
    return { date: p.year + '-' + p.month + '-' + p.day, hour: +p.hour, hm: p.hour + ':' + p.minute };
  } catch (e) { return { date: isoDate(d), hour: d.getHours(), hm: String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0') }; }
}
/* Convert a wall-clock date + time in the user's timezone to a UTC Date. */
function zonedToUtc(dateStr, hm) {
  var p = dateStr.split('-'), h = hm.split(':'), guess = Date.UTC(+p[0], +p[1] - 1, +p[2], +h[0], +h[1]);
  try {
    var q = {}; new Intl.DateTimeFormat('en-CA', { timeZone: tzName(), year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
      .formatToParts(new Date(guess)).forEach(function (x) { q[x.type] = x.value; });
    var shown = Date.UTC(+q.year, +q.month - 1, +q.day, +q.hour, +q.minute);
    return new Date(guess - (shown - guess));
  } catch (e) { return new Date(+p[0], +p[1] - 1, +p[2], +h[0], +h[1]); }
}
function isoDate(d) { var z = new Date(d.getTime() - d.getTimezoneOffset() * 60000); return z.toISOString().slice(0, 10); }
function fmtDate(iso, opts) {
  var p = iso.split('-'); var d = new Date(+p[0], +p[1] - 1, +p[2]);
  return d.toLocaleDateString(S.lang === 'th' ? 'th-TH' : 'en-GB', opts || { weekday: 'long', day: 'numeric', month: 'long' });
}
function addDays(iso, n) { var p = iso.split('-'); var d = new Date(+p[0], +p[1] - 1, +p[2] + n); return isoDate(d); }

/* Mirror of app/web/scoring.py so the plate score updates live while editing. */
function mealScore(kcal, p, c, f, target) {
  if (kcal <= 0) return 70;
  var e = Math.max(kcal, p * 4 + c * 4 + f * 9, 1), pk = p * 4 / e, ck = c * 4 / e, fk = f * 9 / e, s = 72;
  if (pk >= 0.15) s += Math.min(16, (pk - 0.15) * 110); else s -= (0.15 - pk) * 90;
  if (fk > 0.35) s -= (fk - 0.35) * 130;
  if (ck > 0.60) s -= (ck - 0.60) * 90;
  var share = kcal / Math.max(target, 1);
  if (share > 0.40) s -= (share - 0.40) * 90; else if (share < 0.25) s += 4;
  return Math.round(clamp(s, 5, 98));
}

/* ------------------------------------------------------------------ *
 * Icons (24px stroke set, inherited from EatNice and extended)
 * ------------------------------------------------------------------ */
var I = {
  flame: 'M12 2c1 3 4 5 4 9a4 4 0 0 1-8 0c0-1.5.5-2.5 1.2-3.4C9.5 9.5 11 8 12 2zM8.5 14.5A3.5 3.5 0 0 0 12 22a5 5 0 0 0 5-5',
  check: 'M20 6 9 17l-5-5', chev: 'M9 18l6-6-6-6', chevl: 'M15 18l-6-6 6-6',
  cam: 'M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2zM12 17a4 4 0 1 0 0-8 4 4 0 0 0 0 8z',
  search: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM21 21l-4.35-4.35',
  plus: 'M12 5v14M5 12h14', x: 'M18 6 6 18M6 6l12 12',
  bolt: 'M13 2 3 14h9l-1 8 10-12h-9l1-8z',
  bowl: 'M3 11h18a9 9 0 0 1-18 0zM7 11c0-3 2-4 2-6M12 11c0-2 1-3 1-5',
  scale: 'M12 3v4M5 21h14M7 7h10l3 10H4z',
  pill: 'M10.5 20.5a5 5 0 0 1-7-7l10-10a5 5 0 0 1 7 7zM8.5 8.5l7 7',
  heart: 'M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 0 0-7.8 7.8l1.1 1L12 21l7.7-7.6 1.1-1a5.5 5.5 0 0 0 0-7.8z',
  gear: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-2.9 1.2 2 2 0 1 1-4 0 1.7 1.7 0 0 0-2.9-1.2l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1A1.7 1.7 0 0 0 3 15a2 2 0 1 1 0-4 1.7 1.7 0 0 0 1.2-2.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1A1.7 1.7 0 0 0 10 4.1a2 2 0 1 1 4 0 1.7 1.7 0 0 0 2.9 1.2l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1A1.7 1.7 0 0 0 21 11a2 2 0 1 1 0 4z',
  upload: 'M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12',
  edit: 'M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7M18.5 2.5a2.1 2.1 0 0 1 3 3L12 15l-4 1 1-4z',
  target: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8z',
  clock: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2',
  home: 'M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z',
  book: 'M4 19.5A2.5 2.5 0 0 1 6.5 17H20V3H6.5A2.5 2.5 0 0 0 4 5.5zM4 19.5A2.5 2.5 0 0 0 6.5 22H20v-5',
  chart: 'M3 3v18h18M7 15l4-4 3 3 6-6',
  trash: 'M3 6h18M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6',
  shield: 'M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z',
  globe: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM2 12h20M12 2a15 15 0 0 1 0 20M12 2a15 15 0 0 0 0 20',
  sun: 'M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM12 1v2M12 21v2M4.2 4.2l1.4 1.4M18.4 18.4l1.4 1.4M1 12h2M21 12h2M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4',
  down: 'M23 18l-9.5-9.5-5 5L1 6M17 18h6v-6', up: 'M23 6l-9.5 9.5-5-5L1 18M17 6h6v6',
  run: 'M13 4a2 2 0 1 0 0-.01M8 21l3-6-2-3 1-5 3 2 3 1M6 12l3-1M14 16l3 3',
  walk: 'M13 4a2 2 0 1 0 0-.01M10 21l2-5 2 2v3M8 13l1-5 3-1 2 3 3 1',
  bike: 'M5 18a3 3 0 1 0 0-.01M19 18a3 3 0 1 0 0-.01M6 18l4-9h5M14 9l3 9M9 6h4',
  gym: 'M4 9v6M20 9v6M7 6v12M17 6v12M7 12h10',
  swim: 'M2 18c2 0 2-1.5 4-1.5s2 1.5 4 1.5 2-1.5 4-1.5 2 1.5 4 1.5 2-1.5 4-1.5M8 14l4-6 4 3M15 6a2 2 0 1 0 0-.01',
  yoga: 'M12 4a2 2 0 1 0 0-.01M4 20l4-3 4 1 4-1 4 3M12 8v10M7 12l5-2 5 2',
  ball: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 7l4 3-1.5 5h-5L8 10z',
  link: 'M10 13a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1 1M14 11a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1-1',
  flag: 'M4 22V4M4 4h13l-2 4 2 4H4',
  act: 'M22 12h-4l-3 9L9 3l-3 9H2',
  calendar: 'M8 2v4M16 2v4M3 10h18M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z',
  shuffle: 'M16 3h5v5M4 20 21 3M21 16v5h-5M15 15l6 6M4 4l5 5',
  info: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 16v-4M12 8h.01',
  users: 'M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM23 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75',
  copy: 'M20 9h-9a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h9a2 2 0 0 0 2-2v-9a2 2 0 0 0-2-2zM5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1',
  crown: 'M3 18h18M4 8l4 4 4-7 4 7 4-4-2 10H6z', lock: 'M5 11h14v10H5zM8 11V7a4 4 0 0 1 8 0v4', star: 'M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z',
  printer: 'M6 9V2h12v7M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2M6 14h12v8H6z'
};
function ic(n, s, c) {
  s = s || 18;
  return '<svg width="' + s + '" height="' + s + '" viewBox="0 0 24 24" fill="none" stroke="' + (c || 'currentColor') +
    '" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' + I[n] + '"/></svg>';
}

/* ------------------------------------------------------------------ *
 * Components
 * ------------------------------------------------------------------ */
var RID = 0;
function ring(size, st, pct, col, inner, label) {
  var r = (size - st) / 2, c = 2 * Math.PI * r, o = c * (1 - clamp(pct, 0, 1)), defs = '';
  if (Array.isArray(col)) {
    var gid = 'rg' + (++RID);
    defs = '<defs><linearGradient id="' + gid + '" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="' + col[0] + '"/><stop offset="1" stop-color="' + col[1] + '"/></linearGradient></defs>';
    col = 'url(#' + gid + ')';
  }
  return '<div role="img" aria-label="' + esc(label || '') + '" style="position:relative;width:' + size + 'px;height:' + size + 'px;flex-shrink:0">' +
    '<svg width="' + size + '" height="' + size + '" style="transform:rotate(-90deg);display:block;overflow:visible" aria-hidden="true">' + defs +
    '<circle cx="' + size / 2 + '" cy="' + size / 2 + '" r="' + r + '" fill="none" style="stroke:var(--surface-2)" stroke-width="' + st + '"/>' +
    '<circle class="rp" cx="' + size / 2 + '" cy="' + size / 2 + '" r="' + r + '" fill="none" stroke="' + col + '" stroke-width="' + st +
    '" stroke-linecap="round" stroke-dasharray="' + c.toFixed(1) + '" stroke-dashoffset="' + o.toFixed(1) + '" style="transition:stroke-dashoffset .8s cubic-bezier(.2,.8,.2,1)"/></svg>' +
    '<div style="position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center">' + inner + '</div></div>';
}
// Draw the rice between the rear opening and the near lip of the bowl.
function homeRice(progress) {
  var fill = clamp(progress, 0, 1);
  var overflow = clamp((progress - 1) / .45, 0, 1);
  var grains = '<path d="M66 89l3-1m4 2 2-2m4 1 3 1m4-2 3 1m3-2 2 1" fill="none" stroke="#fbf2df" stroke-width="2" stroke-linecap="round"/>';
  if (fill < .04) return grains;

  var width = (.52 + .48 * fill + .08 * overflow).toFixed(3);
  var height = (.12 + .82 * fill + .15 * overflow).toFixed(3);
  return '<g transform="translate(80 95) scale(' + width + ' ' + height + ') translate(-80 -95)">' +
    '<path d="M26 94C25 84 31 73 41 72C39 59 50 49 62 51C65 37 76 31 88 35C96 36 102 42 105 49C119 48 130 58 129 71C141 74 145 86 136 94C115 101 49 101 26 94Z" fill="url(#homeRiceCloud)" stroke="#f8f1df" stroke-width="1.1"/>' +
    '<path d="M31 89C32 80 40 75 49 77C51 66 62 60 73 64C76 53 86 49 96 53C105 56 109 62 109 70C120 67 133 74 135 85C115 97 55 100 31 89Z" fill="url(#homeRiceFold)" opacity=".68"/>' +
    '<path d="M49 63C52 57 57 55 62 55M70 51C75 42 83 40 90 43M109 55C116 55 121 60 122 66" fill="none" stroke="#fffef7" stroke-opacity=".82" stroke-width="2" stroke-linecap="round"/>' +
    '<path d="M46 82l2-1m10-7 3-1m-2 13 3-2m8-4 3 1m6-23 2-2m2 17 3-1m2 15 3-1m7-22 3 1m2 14 2-2m6 12 3-1m7-10 2 1" fill="none" stroke="#baa582" stroke-opacity=".45" stroke-width="1.7" stroke-linecap="round"/>' +
    '</g>';
}

function homeBowl(progress, face, badge, active, worried, look, hat) {
  var glaze = look === 'gold' ? ['#fff2b8', '#ffd86b', '#b47a1c'] :
    look === 'sakura' ? ['#ffdde9', '#ffb3cb', '#c45a7c'] : ['#b4edce', '#66bc96', '#27765e'];
  return '<defs>' +
    '<linearGradient id="homeRiceCloud" x2="0" y2="1"><stop stop-color="#fffdf5"/><stop offset=".55" stop-color="#f7efdc"/><stop offset="1" stop-color="#ccba96"/></linearGradient>' +
    '<linearGradient id="homeRiceFold" x2="0" y2="1"><stop stop-color="#fffdf3"/><stop offset="1" stop-color="#d7c5a3"/></linearGradient>' +
    '<linearGradient id="homeJadeGlaze" x1="0" y1="0" x2=".8" y2="1"><stop stop-color="' + glaze[0] + '"/><stop offset=".39" stop-color="' + glaze[1] + '"/><stop offset="1" stop-color="' + glaze[2] + '"/></linearGradient>' +
    '<linearGradient id="homeBowlWell" x2="0" y2="1"><stop stop-color="#468b75"/><stop offset="1" stop-color="#205342"/></linearGradient>' +
    '</defs>' +
    '<ellipse class="hb-shadow" cx="80" cy="150" rx="37" ry="4.5" fill="#051b14" opacity=".38"/>' +
    '<g class="hb-steam" fill="none" stroke="#f4fbf7" stroke-width="2.6" stroke-linecap="round"><path d="M62 48q-5-7 0-13t0-13"/><path d="M80 42q-5-7 0-13t0-13"/><path d="M98 48q-5-7 0-13t0-13"/></g>' +
    '<g class="hb-body">' +
    '<ellipse cx="80" cy="87" rx="59" ry="13" fill="url(#homeBowlWell)" stroke="#a6d9bf" stroke-width="2.4"/>' +
    homeRice(progress) +
    '<path d="M21 87C30 100 130 100 139 87C135 120 113 142 80 143C47 142 25 120 21 87Z" fill="url(#homeJadeGlaze)" stroke="#a1d7bd" stroke-width="1.1"/>' +
    '<path d="M22 87C34 100 125 100 138 87" fill="none" stroke="#dcf8e8" stroke-width="2.5" stroke-linecap="round"/>' +
    '<path d="M30 103C35 119 45 130 55 134" fill="none" stroke="#e1f8ed" stroke-opacity=".36" stroke-width="2" stroke-linecap="round"/>' +
    '<path d="M59 141Q80 147 101 141" fill="none" stroke="#1b5a49" stroke-width="2.4" stroke-linecap="round"/>' +
    (active ? '<path d="M28 98q11 4 23 5" fill="none" stroke="#ffb293" stroke-width="3.3" stroke-linecap="round"/>' : '') +
    (progress > 1 ? '<path d="M122 72C131 68 140 74 139 83C147 84 150 91 146 97C142 104 134 101 132 95C126 100 118 95 120 89C115 86 116 77 122 72Z" fill="url(#homeRiceCloud)" stroke="#f8f1df" stroke-width="1.2"/><path d="M147 107l3 3m-8 4 2 2" stroke="#f2e6cc" stroke-width="2.5" stroke-linecap="round"/>' : '') +
    '<g transform="translate(0 37) scale(1 .94)">' + face + '</g>' +
    (worried ? '<path d="M113 108q6 8 1 11q-6-2-1-11Z" fill="#bce9e5" stroke="#e3fbf7" stroke-width=".8"/>' : '') +
    hat + '</g>' + badge;
}

function buddySvg(mood, size, opts) {
  opts = opts || {}; mood = mood || 'okay';
  var ink = '#1E2A23', E = '', M = '', extra = '';
  var openEyes = '<g class="bd-eyes"><circle cx="64" cy="70" r="5.2" fill="' + ink + '"/><circle cx="96" cy="70" r="5.2" fill="' + ink + '"/><circle cx="65.8" cy="68.2" r="1.7" fill="#fff"/><circle cx="97.8" cy="68.2" r="1.7" fill="#fff"/></g>';
  if (mood === 'happy') {
    E = '<path d="M57 72q7-9 14 0M89 72q7-9 14 0" stroke="' + ink + '" stroke-width="3.6" fill="none" stroke-linecap="round"/>';
    M = '<path d="M67 80q13 15 26 0z" fill="#3A1F22"/><path d="M73 86q7 4 14 0" fill="#FF7A8A"/>';
    extra = '<g class="bd-spark"><path d="M24 44l3 7 7 3-7 3-3 7-3-7-7-3 7-3z" fill="#C6F25E"/><path d="M134 30l2 5 5 2-5 2-2 5-2-5-5-2 5-2z" fill="#FFD166"/><path d="M140 70l1.6 4 4 1.6-4 1.6-1.6 4-1.6-4-4-1.6 4-1.6z" fill="#7BE38C"/></g>';
  } else if (mood === 'smiling') {
    E = openEyes;
    M = '<path d="M69 81q11 14 22 0z" fill="#3A1F22"/><path d="M75 86q5 3 10 0" fill="#FF9AA6"/>';
  } else if (mood === 'worried') {
    E = openEyes + '<path d="M56 65l12-8M92 57l12 8" stroke="' + ink + '" stroke-width="2.8" stroke-linecap="round"/>';
    M = '<path d="M70 89q10-12 20 0" stroke="#3A1F22" fill="none" stroke-width="3.2" stroke-linecap="round"/>';
    extra = '<path class="bd-sweat" d="M121 65q6 9 0 13q-6-4 0-13z" fill="#8FD3FF"/>';
  } else if (mood === 'sleepy') {
    E = '<path d="M57 70q7 6 14 0M89 70q7 6 14 0" stroke="' + ink + '" stroke-width="3.4" fill="none" stroke-linecap="round"/>';
    M = '<ellipse cx="80" cy="85" rx="3.6" ry="4.4" fill="#3A1F22"/>';
    extra = '<g class="bd-z" font-family="Sora,Inter,sans-serif" font-weight="700" fill="#8FB4FF"><text x="116" y="44" font-size="16">z</text><text x="128" y="30" font-size="12">z</text><text x="138" y="18" font-size="9">z</text></g>';
  } else if (mood === 'hungry') {
    E = '<path d="M57 60l10 4M103 60l-10 4" stroke="' + ink + '" stroke-width="2.6" stroke-linecap="round"/>' + openEyes.replace(/r="5.2"/g, 'r="6.4"');
    M = '<ellipse cx="80" cy="86" rx="6.5" ry="7.5" fill="#3A1F22"/><path class="bd-drool" d="M86 91q3 6 0 9q-3-3 0-9z" fill="#8FD3FF"/>';
  } else if (mood === 'sluggish') {
    E = '<path d="M57 72h14M89 72h14" stroke="' + ink + '" stroke-width="3.6" stroke-linecap="round"/><path d="M59 77q5 3 10 0M91 77q5 3 10 0" stroke="#B9AFA0" stroke-width="2" fill="none" stroke-linecap="round"/>';
    M = '<path d="M71 87q4.5-4 9 0t9 0" stroke="#3A1F22" stroke-width="3" fill="none" stroke-linecap="round"/>';
    extra = '<path class="bd-sweat" d="M118 50q5 8 0 12q-5-4 0-12z" fill="#8FD3FF"/>';
  } else if (mood === 'stuffed') {
    E = '<path d="M59 65l9 5-9 5M101 65l-9 5 9 5" stroke="' + ink + '" stroke-width="3.4" fill="none" stroke-linecap="round" stroke-linejoin="round"/>';
    M = '<path d="M73 86h14" stroke="#3A1F22" stroke-width="3.2" stroke-linecap="round"/>';
    extra = '<g class="bd-puff" fill="#fff" stroke="#DDE7E1" stroke-width="1.5"><circle cx="122" cy="58" r="4"/><circle cx="130" cy="48" r="3"/><circle cx="136" cy="40" r="2"/></g>';
  } else {
    E = openEyes;
    M = '<path d="M71 83q9 8 18 0" stroke="#3A1F22" stroke-width="3.2" fill="none" stroke-linecap="round"/>';
  }
  var blush = '<circle cx="54" cy="81" r="' + (mood === 'stuffed' ? 7.5 : 5.5) + '" fill="#FF8FA0" opacity=".45"/><circle cx="106" cy="81" r="' + (mood === 'stuffed' ? 7.5 : 5.5) + '" fill="#FF8FA0" opacity=".45"/>';
  var band = opts.active ? '<path d="M38 60Q80 38 122 60" stroke="#FF6B5E" stroke-width="8" fill="none" stroke-linecap="round"/><path d="M121 59l12-5-3 9z" fill="#FF6B5E"/>' : '';
  var badgePosition = opts.calorieProgress == null ? '118 112' : '43 124';
  var badge = opts.streak >= 3 ? '<g transform="translate(' + badgePosition + ')"><circle r="15" fill="#FFF3E0" stroke="#FFB547" stroke-width="2"/><path d="M0-9c1 3 4 5 4 9a4 4 0 0 1-8 0c0-1.5.5-2.5 1.2-3.4C-1.5-2.5 0-4 0-9z" fill="#FF8A3D"/></g>' : '';
  var st = opts.style || 'classic';
  if (st === 'bowl' && opts.calorieProgress == null) opts.calorieProgress = .7;  // the realistic bowl look always shows rice
  var bowlA = st === 'gold' ? '#FFD86B' : st === 'sakura' ? '#FFB3CB' : '#3CCB6E', bowlB = st === 'gold' ? '#D99A1E' : st === 'sakura' ? '#E86A93' : '#0F8F49';
  var wave = st === 'gold' ? '#FFF3B0' : st === 'sakura' ? '#FFFFFF' : '#C6F25E';
  var hat = st === 'chef' ? '<path d="M52 40c-10-2-12-16 0-18 2-10 18-12 22-4 6-8 22-4 20 6 12 0 12 16 0 16z" fill="#fff" stroke="#E3E8E5" stroke-width="2"/><rect x="54" y="36" width="52" height="10" rx="3" fill="#fff" stroke="#E3E8E5" stroke-width="2"/>'
    : st === 'crown' ? '<path d="M56 38l6-16 9 10 9-14 9 14 9-10 6 16z" fill="#FFC531" stroke="#E09A00" stroke-width="2" stroke-linejoin="round"/><circle cx="80" cy="18" r="3" fill="#FF6B5E"/>'
    : st === 'sakura' ? '<g transform="translate(112 44)"><g fill="#FF9DBB">' + [0, 72, 144, 216, 288].map(function (a) { return '<ellipse cx="0" cy="-6" rx="4" ry="6" transform="rotate(' + a + ')"/>'; }).join('') + '</g><circle r="3" fill="#FFE08A"/></g>' : '';
  var shades = st === 'shades' ? '<g><rect x="54" y="63" width="20" height="13" rx="5" fill="#16211B"/><rect x="86" y="63" width="20" height="13" rx="5" fill="#16211B"/><path d="M74 68h12" stroke="#16211B" stroke-width="3"/><path d="M58 66l6 0" stroke="#fff" stroke-width="2" opacity=".5"/></g>' : '';
  if (opts.calorieProgress != null) {
    return '<svg class="buddy home-buddy" width="' + size + '" height="' + size +
      '" viewBox="0 0 160 160" role="img" aria-label="' + esc(t('m_' + mood)) + '">' +
      homeBowl(opts.calorieProgress, blush + E + shades + M, badge, opts.active, mood === 'worried', st, hat) + '</svg>';
  }
  var grains = [[52, 52, -20], [70, 44, 10], [92, 46, -10], [108, 56, 25], [46, 66, 40], [116, 70, -35], [80, 40, 0]]
    .map(function (g) { return '<ellipse cx="' + g[0] + '" cy="' + g[1] + '" rx="4" ry="2.2" transform="rotate(' + g[2] + ' ' + g[0] + ' ' + g[1] + ')" fill="#F1EBDD"/>'; }).join('');
  return '<svg class="buddy bd-' + mood + '" width="' + size + '" height="' + size + '" viewBox="0 0 160 160" role="img" aria-label="' + esc(t('m_' + mood)) + '">' +
    '<defs><linearGradient id="bdBowl-' + st + '" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="' + bowlA + '"/><stop offset="1" stop-color="' + bowlB + '"/></linearGradient></defs>' +
    '<ellipse class="bd-shadow" cx="80" cy="150" rx="44" ry="6" fill="#000" opacity=".18"/>' +
    '<g class="bd-body">' +
    '<path d="M30 92C30 52 56 32 80 32s50 20 50 60z" fill="#FFFDF7"/>' + grains + band +
    '<path d="M20 88h120c0 34-28 56-60 56S20 122 20 88z" fill="url(#bdBowl-' + st + ')"/>' +
    '<ellipse cx="80" cy="88" rx="60" ry="6.5" fill="#E7F8EC"/>' +
    '<path d="M34 110q8-6 16 0t16 0 16 0 16 0 16 0 16 0" stroke="' + wave + '" stroke-width="3" fill="none" stroke-linecap="round" opacity=".9"/>' +
    blush + E + shades + M + hat + '</g>' + extra + badge + '</svg>';
}
function buddyLine(d, m) {
  var n = d.entries.length;
  var s = t(m === 'okay' ? 'bud_content' : 'bud_' + m, { n: n });
  if (d.exercise && d.exercise.minutes >= 20 && n) s += ' ' + t('bud_active');
  return s;
}
function macroBar(lb, v, tg, col) {
  var pc = tg ? clamp(Math.round(v / tg * 100), 0, 100) : 0;
  return '<div style="margin-bottom:14px"><div class="between" style="margin-bottom:6px"><span class="cap">' + lb + '</span>' +
    (det() ? '<span class="tiny num">' + Math.round(v) + ' / ' + tg + ' g</span>' : '') +
    '</div><div class="bar" role="progressbar" aria-label="' + esc(lb) + '" aria-valuenow="' + pc + '" aria-valuemin="0" aria-valuemax="100"><i style="width:' + pc + '%;background:' + col + '"></i></div></div>';
}
var ALLERGENS = ['peanut', 'tree_nut', 'shellfish', 'fish', 'egg', 'milk', 'soy', 'wheat', 'sesame'];
function allergyHits(list, names) {
  var mine = (S.me && S.me.prefs.allergies) || [], other = (S.me && S.me.prefs.allergy_other) || '';
  var hits = (list || []).filter(function (a) { return mine.indexOf(a) >= 0; }).map(function (a) { return t('al_' + a); });
  other.split(/[,;\n]/).map(function (x) { return x.trim(); }).filter(function (x) { return x.length >= 3; }).forEach(function (x) {
    if ((names || '').toLowerCase().indexOf(x.toLowerCase()) >= 0) hits.push(x);
  });
  return hits;
}
function photoThumb(m, sz) {
  return m.photo_url ? '<button class="pthumb" data-act="photo" data-v="' + esc(m.photo_url) + '" data-credit="' + esc(m.photo_credit || '') + '" data-cap="' + esc(dishName(m)) + '" style="width:' + sz + 'px;height:' + sz + 'px" aria-label="' + esc(dishName(m)) + '"><img src="' + esc(m.photo_url) + '" alt="" loading="lazy"></button>' : thumb(m.score, sz);
}
function thumb(sc, sz) {
  sz = sz || 44;
  var bg = sc == null ? 'var(--surface-2)' : 'var(--' + bk(sc) + '-soft)';
  return '<div class="thumb" style="width:' + sz + 'px;height:' + sz + 'px;background:' + bg + ';color:' + bc(sc) + '">' + ic('bowl', Math.round(sz * .46)) + '</div>';
}
function scorePill(sc) { return '<span class="pill ' + bk(sc) + ' num">' + (det() ? sc : bl(sc)) + '</span>'; }
function avatar(name, sz, me) {
  sz = sz || 34;
  var init = (name || 'G').trim().charAt(0).toUpperCase() || 'G';
  return '<div aria-hidden="true" style="width:' + sz + 'px;height:' + sz + 'px;border-radius:50%;flex-shrink:0;display:flex;align-items:center;justify-content:center;font-size:' +
    Math.round(sz * .4) + 'px;font-weight:600;background:' + (me ? 'var(--accent)' : 'var(--surface-2)') + ';color:' + (me ? '#fff' : 'var(--ink)') + '">' + esc(init) + '</div>';
}
function sectionHead(eyebrow, title, sub) {
  return '<section class="hero wrap"><div class="eyebrow">' + eyebrow + '</div><h1>' + title + '</h1>' + (sub ? '<div class="sub">' + sub + '</div>' : '') + '</section>';
}
function segBtns(act, cur, opts, full) {
  return '<div class="seg' + (full ? ' full' : '') + '" role="group">' + opts.map(function (o) {
    return '<button type="button" data-act="' + act + '" data-v="' + o[0] + '" aria-pressed="' + (String(cur) === String(o[0])) + '">' + o[1] + '</button>';
  }).join('') + '</div>';
}
function emptyState(icon, text, cta) {
  return '<div class="empty"><div class="ic">' + ic(icon, 22) + '</div><div>' + text + '</div>' + (cta ? '<div style="margin-top:14px">' + cta + '</div>' : '') + '</div>';
}
function skeleton() {
  return '<div class="view wrap"><section class="hero"><div class="shim" style="height:18px;width:160px;margin:0 auto"></div>' +
    '<div class="shim" style="height:84px;width:180px;margin:16px auto 0"></div><div class="shim" style="height:20px;width:min(420px,80%);margin:18px auto 0"></div></section>' +
    '<div class="grid"><div class="card c7"><div class="shim" style="height:170px"></div></div><div class="card c5"><div class="shim" style="height:170px"></div></div></div></div>';
}

/* ------------------------------------------------------------------ *
 * State
 * ------------------------------------------------------------------ */
var S = {
  lang: store('gindee.lang') || ((navigator.language || '').indexOf('th') === 0 ? 'th' : 'en'),
  theme: store('gindee.theme') || 'system',
  view: 'today', me: null, account: null, day: null, dayDate: null, hist: null, histDays: 7, macro: 'all', macroDate: null, weights: null, intake: null, meds: null,
  scan: { stage: 'idle', items: [], photo: null, date: null, slot: guessSlot(), confidence: null, notes: '', q: '', results: null, err: '' },
  ex: null, exDays: 7, exForm: null, plan: null, planStart: null, pAdd: null, pTarget: null, modal: null, cameraStream: null, onb: null, busy: false
};

/* ------------------------------------------------------------------ *
 * Chrome
 * ------------------------------------------------------------------ */
var NAV = [['today', 'home'], ['log', 'cam'], ['plan', 'calendar'], ['exercise', 'run'], ['history', 'chart'], ['circle', 'users']];
var TABS = [['today', 'home'], ['plan', 'calendar'], ['log', 'cam'], ['circle', 'users'], ['history', 'chart']];
var ALIAS = { diary: 'history', trends: 'history' };
function applyTheme() {
  var r = document.documentElement;
  if (S.theme === 'system') r.removeAttribute('data-theme'); else r.setAttribute('data-theme', S.theme);
  r.lang = S.lang;
}
function chrome() {
  var ready = S.me && S.me.onboarded;
  document.getElementById('links').innerHTML = ready ? NAV.map(function (n) {
    return '<a href="#/' + n[0] + '" class="' + (S.view === n[0] ? 'on' : '') + '"' + (S.view === n[0] ? ' aria-current="page"' : '') + '>' + t(n[0]) + '</a>';
  }).join('') : '';
  var streak = S.day ? S.day.streak : 0;
  var dp = document.getElementById('demopill');
  if (S.me && S.me.demo && !dp) { dp = document.createElement('span'); dp.id = 'demopill'; dp.className = 'demo-pill'; document.querySelector('.brand').appendChild(dp); }
  if (dp) { dp.textContent = t('demo_tag'); dp.title = t('demo_tip'); dp.hidden = !(S.me && S.me.demo); }
  document.getElementById('navr').innerHTML = ready ?
    ((streak ? '<span class="streak" title="' + esc(t('streak_tip', { n: streak })) + '">' + ic('flame', 14) + '<span class="num">' + streak + '</span></span>' : '') +
      (S.me.prefs.premium ? '<a class="prem-chip" href="#/report">' + ic('crown', 14) + '<span class="hide-sm">' + t('report') + '</span></a>' : '<a class="prem-chip" href="#/premium">' + ic('crown', 14) + '<span class="hide-sm">' + t('go_premium') + '</span></a>') +
      '<a class="btn sm cta" href="#/log">' + ic('plus', 14) + t('log_meal') + '</a>' +
      '<a class="av ' + (S.view === 'settings' ? 'on' : '') + '" href="#/settings" aria-label="' + esc(t('settings')) + '">' + esc((S.me.prefs.display_name || 'G').charAt(0).toUpperCase()) + '</a>')
    : '<button class="btn sm ghost" data-act="lang" data-v="' + (S.lang === 'th' ? 'en' : 'th') + '">' + ic('globe', 14) + (S.lang === 'th' ? 'English' : 'ไทย') + '</button>';
  document.getElementById('tabbar').innerHTML = ready ? TABS.map(function (n) {
    var on = S.view === n[0];
    if (n[0] === 'log') return '<a href="#/log" class="fab" aria-label="' + esc(t('log_meal')) + '"><span class="f">' + ic('plus', 22) + '</span></a>';
    return '<a href="#/' + n[0] + '" class="' + (on ? 'on' : '') + '"' + (on ? ' aria-current="page"' : '') + '>' + ic(n[1], 21) + '<small>' + t(n[0]) + '</small></a>';
  }).join('') : '';
  document.getElementById('tabbar').style.display = ready ? '' : 'none';
  var el = document.getElementById('dayline');
  if (S.day && S.day.is_today && ready) {
    var pct = clamp(S.day.totals.kcal / S.day.budget, 0, 1);
    el.style.width = (pct * 100).toFixed(1) + '%';
    el.style.background = bc(S.day.score);
  } else el.style.width = '0';
  document.getElementById('foot').textContent = t('foot');
}

/* ------------------------------------------------------------------ *
 * Toasts / modal
 * ------------------------------------------------------------------ */
function toast(msg, err) {
  var box = document.getElementById('toasts'), el = document.createElement('div');
  el.className = 'toast' + (err ? ' err' : '');
  el.innerHTML = (err ? ic('info', 16) : ic('check', 16)) + '<span></span>';
  el.lastChild.textContent = msg;
  box.appendChild(el);
  setTimeout(function () { el.style.transition = 'opacity .3s'; el.style.opacity = '0'; setTimeout(function () { el.remove(); }, 300); }, 2200);
}
function errMsg(e) { return e && e.status ? t('err_generic') : t('err_net'); }
var lastFocus = null;
function openModal(html, wide, label) {
  if (!document.querySelector('.ovl')) lastFocus = document.activeElement;
  document.getElementById('modal').innerHTML = '<div class="ovl" data-act="closemodal"><div class="modal' + (wide ? ' wide' : '') +
    '" role="dialog" aria-modal="true" aria-label="' + esc(label || '') + '" data-stop="1">' + html + '</div></div>';
  var f = document.querySelector('.modal [autofocus]') || document.querySelector('.modal input, .modal button:not([data-act="closemodal"])');
  if (f) f.focus();
}
function closeModal() {
  stopMealCamera();
  document.getElementById('modal').innerHTML = ''; S.modal = null;
  if (lastFocus && lastFocus.focus) { try { lastFocus.focus(); } catch (e) {} }
}
function modalHead(title, sub) {
  return '<div class="between" style="align-items:flex-start;margin-bottom:20px"><div><h3 style="font-size:22px">' + title + '</h3>' +
    (sub ? '<div class="cap" style="margin-top:4px">' + sub + '</div>' : '') + '</div>' +
    '<button class="iconbtn" data-act="closemodal" aria-label="' + esc(t('close')) + '">' + ic('x', 16) + '</button></div>';
}

/* ------------------------------------------------------------------ *
 * Data loading
 * ------------------------------------------------------------------ */
function loadMe() { return api('/me').then(function (me) { S.me = me; if (me.lang && !store('gindee.lang')) S.lang = me.lang; }); }
function loadDay(d) {
  return api('/day' + (d ? '?date=' + d : '')).then(function (r) {
    if (r.is_today) { S.today = r; S.day = r; }
    if ((d || null) === (S.diaryDate || null) || (!S.diaryDate && r.is_today)) S.dayView = r;
  });
}
function loadHist() { return api('/history?days=' + S.histDays).then(function (r) { S.hist = r; }); }
function loadWeights() { return api('/weights').then(function (r) { S.weights = r; }); }
function loadIntake() { return api('/intake').then(function (r) { S.intake = r; }); }
function loadPlan() { return api('/plan?days=7' + (S.planStart ? '&start=' + S.planStart : '')).then(function (r) { S.plan = r; S.planStart = r.start; }); }
function loadExercise() { return api('/exercise?days=' + S.exDays).then(function (r) { S.ex = r; }); }
function loadCircle() { return api('/circle').then(function (r) { S.circle = r; }); }
function loadPopular() { if (S.scan.results) return Promise.resolve(); return api('/foods?limit=12').then(function (r) { S.scan.popular = r.items; }); }

var LOADERS = {
  today: function () { return Promise.all([loadDay(), loadWeights(), loadIntake()]); },
  log: function () { return Promise.all([loadPopular(), S.today ? null : loadDay()]); },
  history: function () { return Promise.all([loadHist(), loadWeights(), loadDay(S.diaryDate), S.diaryDate ? loadDay() : null]); },
  plan: function () { return Promise.all([loadPlan(), S.today ? null : loadDay()]); },
  exercise: function () { return Promise.all([loadExercise(), loadDay()]); },
  settings: function () { return S.today ? null : loadDay(); },
  circle: function () { return Promise.all([loadCircle(), S.today ? null : loadDay()]); },
  buddy: function () { return Promise.all([api('/game').then(function (r) { S.game = r; }), loadDay()]); },
  premium: function () { return api('/premium').then(function (r) { S.premium = r; }); },
  report: function () { return S.me.prefs.premium ? api('/report?days=' + (S.repDays || 7)).then(function (r) { S.report = r; }) : api('/premium').then(function (r) { S.premium = r; }); },
  profile: function () { return null; }
};

function wellnessCard(d) {
  var I = S.intake || { water_cups: 0, water_ml: 0, msg_mg: 0, supplements: [] };
  var minutes = d.exercise.minutes || 0;
  var activityTip = minutes >= 30 ? t('activity_recovery', { n: minutes }) : minutes > 0 ? t('activity_some', { n: minutes }) : t('activity_walk');
  return '<div class="card c12 pad-lg"><div class="between wrapx"><div><h3>' + t('wellness_title') + '</h3><div class="tiny">' + t('wellness_sub') + '</div></div></div>' +
    '<div class="grid" style="margin-bottom:0">' +
    '<form id="intakeform" class="card c6 pad-lg"><div class="field"><label for="water-cups">' + t('water_question') + '</label>' +
    '<input class="input num" id="water-cups" type="number" min="0" max="60" step="0.5" value="' + I.water_cups + '" required>' +
    '<div class="tiny">' + t('water_cup_note') + '</div><div class="cap num" style="margin-top:8px">' + t('water_total', { ml: nf(I.water_ml) }) + '</div></div>' +
    '<div class="field" style="margin-top:16px"><label for="msg-mg">' + t('msg_question') + '</label>' +
    '<input class="input num" id="msg-mg" type="number" min="0" max="10000" step="10" value="' + I.msg_mg + '" aria-label="' + esc(t('msg_mg')) + '">' +
    '<div class="tiny">' + t('msg_note') + '</div></div>' +
    '<button class="btn sm" type="submit" style="margin-top:14px">' + t('save_intake') + '</button></form>' +
    '<div class="card c6 pad-lg"><h3>' + t('supplements_title') + '</h3><form id="supplementform" class="col" style="gap:10px;margin-top:14px">' +
    '<div class="field"><label for="supplement-name">' + t('supplement_name') + '</label><input class="input" id="supplement-name" maxlength="80" required></div>' +
    '<div class="field"><label for="supplement-dose">' + t('supplement_dose') + '</label><input class="input" id="supplement-dose" maxlength="80"></div>' +
    '<button class="btn sm" type="submit">' + t('supplement_add') + '</button></form>' +
    (I.supplements.length ? '<div class="list" style="margin-top:16px">' + I.supplements.map(function (s) {
      return '<div class="trow" style="padding:8px 0"><span class="grow"><b>' + esc(s.name) + '</b>' + (s.dose ? '<span class="tiny"> · ' + esc(s.dose) + '</span>' : '') + '</span>' +
        '<button class="iconbtn danger" data-act="delsupplement" data-v="' + s.id + '" aria-label="' + esc(t('remove') + ' ' + s.name) + '">' + ic('x', 15) + '</button></div>';
    }).join('') + '</div>' : '<div class="tiny" style="margin-top:14px">' + t('supplements_empty') + '</div>') +
    '</div>' +
    '<div class="card c6 pad-lg"><h3>' + t('activity_recommendation') + '</h3><div class="cap" style="margin-top:10px">' + activityTip + '</div><div class="tiny" style="margin-top:8px">' + t('activity_safety') + '</div></div>' +
    '<div class="card c6 pad-lg"><h3>' + t('supplement_safety_title') + '</h3><div class="cap" style="margin-top:10px">' + t('supplement_notice') + '</div></div>' +
    '</div></div>';
}

/* ------------------------------------------------------------------ *
 * Views
 * ------------------------------------------------------------------ */
function vToday() {
  var d = S.today, tg = d.targets, tot = d.totals, ds = d.score, col = bc(ds);
  var ex = d.exercise, budget = d.budget, left = budget - tot.kcal, name = S.me.prefs.display_name;
  var calorieProgress = tg.kcal > 0 ? tot.kcal / tg.kcal : 0;
  var bowlLook = d.game && d.game.style === 'bowl';
  // Both looks share the system mood, so the face always matches the score.
  var riceMood = (d.buddy && d.buddy.mood) || 'okay';
  var h = nowParts().hour, greet = h < 12 ? t('morning') : h < 18 ? t('afternoon') : t('evening');
  var verdict = ds == null ? t('v_none') : ds >= 70 ? t('v_good') : ds >= 40 ? t('v_mod') : t('v_care');
  var stats = det()
    ? [[nf(Math.abs(left)), left >= 0 ? t('kcal_left') : t('kcal_over'), left >= 0 ? '' : 'var(--care)'], [nf(tot.kcal), t('eaten') + ' kcal'], [nf(ex.kcal), t('burned') + ' kcal', ex.kcal ? 'var(--good)' : ''], [d.streak, t('day_streak')]]
    : [[bl(ds), t('today'), col], [left >= 0 ? t('room_left') : t('over'), 'kcal', left >= 0 ? 'var(--good)' : 'var(--care)'], [ex.minutes + ' ' + t('min'), t('active_today')], [d.streak, t('day_streak')]];

  var w = S.weights && S.weights.items, wCur = w && w.length ? w[w.length - 1].weight_kg : null, wStart = w && w.length ? w[0].weight_kg : null;
  var gw = S.weights && S.weights.goal_weight_kg, wProg = wCur != null && gw && wStart !== gw ? clamp((wStart - wCur) / (wStart - gw), 0, 1) : null;

  var meals = d.entries.slice().reverse().slice(0, 4);
  var tints = [['target', 'mint'], ['bowl', 'peach'], ['flame', 'violet'], ['bolt', 'sky']];
  var heroCol = ds == null ? ['#5BE37D', '#C6F25E'] : ds >= 70 ? ['#3BE07A', '#C6F25E'] : ds >= 40 ? ['#F5B544', '#FFE08A'] : ['#FF6B5E', '#FFB199'];
  return '<div class="view today-view"><section class="phead wrap"><div class="eyebrow">' + greet + (name ? ', ' + esc(name) : '') + '</div>' +
    '<h1>' + esc(fmtDate(d.date, { weekday: 'long', day: 'numeric', month: 'long' })) + '</h1></section>' +
    '<div class="wrap"><div class="grid">' +
    '<div class="card c5 pad-lg hero-card col" style="gap:14px"><div class="between"><span class="hc-tag">' + t('buddy_tag') + '</span>' +
    (d.streak ? '<span class="streak">' + ic('flame', 13) + '<span class="num">' + d.streak + '</span></span>' : '') + '</div>' +
    '<div class="row" style="gap:14px;align-items:flex-end"><a href="#/buddy" aria-label="' + esc(t('buddy_page')) + '" style="display:block">' + buddySvg(riceMood, 150, {
      active: ex.minutes >= 20, streak: d.streak, calorieProgress: bowlLook ? calorieProgress : null, style: d.game && d.game.style
    }) + '</a>' +
    '<div class="grow" style="min-width:0;padding-bottom:10px"><div class="num" style="font-size:52px;font-weight:700;letter-spacing:-.05em;line-height:1;color:' + (ds == null ? 'var(--hero-ink)' : heroCol[0]) + '">' + (ds == null ? '\u2014' : ds) +
    '<span style="font-size:14px;color:var(--hero-ink2);font-weight:500;letter-spacing:0;margin-left:6px">/ 100 ' + t('score_short') + '</span></div>' +
    '<div style="font-family:var(--f-display);font-size:18px;font-weight:700;margin-top:6px;color:' + (ds == null ? 'var(--hero-ink)' : heroCol[0]) + '">' + t('m_' + riceMood) + '</div></div></div>' +
    (d.game ? '<a class="xpbar" href="#/buddy"><span class="lvl num">' + t('lv', { n: d.game.level }) + '</span><span class="bar grow"><i style="width:' + Math.round((d.game.xp - d.game.level_xp) / Math.max(1, d.game.next_xp - d.game.level_xp) * 100) + '%;background:var(--lime)"></i></span><span class="tiny num" style="color:var(--hero-ink2)">' + t('xp_to_next', { a: nf(d.game.xp), b: nf(d.game.next_xp) }) + '</span></a>' : '') +
    '<div class="bubble">' + esc(buddyLine(d, riceMood)) + '</div>' +
    '<div class="row wrapx" style="gap:6px">' + (d.entries.length ? d.entries.slice(-4).map(function (m) { return '<span class="hchip">' + ic('bowl', 12) + esc(dishName(m)) + '</span>'; }).join('') : '<span class="hchip">' + t('no_meals_yet') + '</span>') + '</div>' +
    (d.cheers && d.cheers.length ? '<div class="hc-cheers">' + d.cheers.map(function (c) { return '<span>' + c.emoji + ' ' + esc(c.from) + '</span>'; }).join('') + '<span class="tiny" style="color:var(--hero-ink2)">' + t('cheered_you') + '</span></div>' : '') +
    '</div>' +
    '<div class="c7 tiles">' + stats.map(function (s, i) {
      return '<div class="tile"><div class="tic tint-' + tints[i][1] + '">' + ic(tints[i][0], 18) + '</div><div class="n num"' + (s[2] ? ' style="color:' + s[2] + '"' : '') + '>' + s[0] + '</div><div class="l">' + s[1] + '</div></div>';
    }).join('') + '</div>' +
    [['cam', t('scan_meal'), 'data-act="go-scan"', 'mint'], ['run', t('log_exercise'), 'data-act="logex"', 'violet'], ['scale', t('log_weight'), 'data-act="logweight"', 'sky']].map(function (q) {
      return '<button class="card tap c4 row" ' + q[2] + '><div class="ic tint-' + q[3] + '">' + ic(q[0]) + '</div><div class="grow"><h3>' + q[1] + '</h3></div>' + ic('chev', 16) + '</button>';
    }).join('') + questsCard(d) +

    '<div class="card c7 pad-lg"><h3>' + t('energy') + '</h3><div class="cap" style="margin-bottom:24px">' + (det() ? t('against_budget', { n: nf(tg.kcal) }) + (ex.earned ? ' + ' + t('earned_back', { n: nf(ex.earned) }) : '') : t('filling')) + '</div>' +
    '<div class="row wrapx" style="gap:34px">' + ring(150, 13, tot.kcal / budget, left >= 0 ? ['#10A452', '#7BE38C'] : ['#E0483B', '#FF9C8F'],
      det() ? '<div class="num" style="font-size:30px;font-weight:700;letter-spacing:-.04em;color:' + (left >= 0 ? 'var(--ink)' : 'var(--care)') + '">' + nf(Math.abs(left)) + '</div><div class="tiny">' + (left >= 0 ? t('kcal_left') : t('kcal_over')) + '</div>'
        : '<div style="font-size:17px;font-weight:600;color:' + (left >= 0 ? 'var(--good)' : 'var(--care)') + '">' + (left >= 0 ? t('room_left') : t('over')) + '</div>', t('energy')) +
    '<div class="grow" style="min-width:200px">' + macroBar(t('protein'), tot.protein_g, tg.protein_g, 'var(--c-protein)') + macroBar(t('carbs'), tot.carbs_g, tg.carbs_g, 'var(--c-carbs)') + macroBar(t('fat'), tot.fat_g, tg.fat_g, 'var(--c-fat)') + '</div></div></div>' +

    '<div class="card c5 pad-lg"><div class="between" style="margin-bottom:6px"><h3>' + t('exercise_today') + '</h3><a class="link" style="font-size:13px" href="#/exercise">' + t('exercise') + ic('chev', 13) + '</a></div>' +
    (ex.items.length ? '<div class="list">' + ex.items.slice().reverse().slice(0, 3).map(exRow).join('') + '</div>' +
      (det() ? '<div class="hr" style="margin:12px 0"></div><div class="between"><span class="cap">' + t('added_budget') + '</span><span class="num" style="color:var(--good);font-weight:500">+' + nf(ex.earned) + ' kcal</span></div>' : '')
      : emptyState('run', t('no_exercise_today'))) +
    '<button class="btn sm ' + (ex.items.length ? 'ghost' : '') + '" style="margin-top:14px" data-act="logex">' + ic('plus', 13) + t('log_exercise') + '</button></div>' +

    '<div class="card w c7"><div class="row" style="align-items:flex-start;gap:16px"><div class="ic tint-sky">' + ic('bolt') + '</div>' +
    '<div class="grow"><h3>' + t('insight') + '</h3><div class="muted" style="margin-top:6px;font-size:16px;line-height:1.55">' + insight() + '</div>' + nudgesHtml(d) + '</div></div></div>' +

    '<div class="card c5"><div class="between" style="margin-bottom:6px"><h3>' + t('meals_today') + '</h3><a class="link" style="font-size:13px" href="#/history">' + t('open_history') + ic('chev', 13) + '</a></div>' +
    (meals.length ? '<div class="list">' + meals.map(function (m) {
      return '<div class="trow" style="padding:10px 0">' + photoThumb(m, 34) + '<div class="grow"><div class="ellipsis" style="font-size:14px">' + esc(dishName(m)) + '</div><div class="tiny">' + t(m.slot) + ' \u00b7 ' + esc(m.time) + '</div></div>' +
        (det() ? '<span class="cap num">' + nf(m.kcal) + '</span>' : '') + scorePill(m.score) + '</div>';
    }).join('') + '</div>' : emptyState('bowl', t('v_none'))) + '</div>' +

    (d.plan && d.plan.length ? '<div class="card w c12"><div class="between" style="margin-bottom:6px"><h3>' + t('up_next') + '</h3><a class="link" style="font-size:13px" href="#/plan">' + t('plan') + ic('chev', 13) + '</a></div><div class="list">' +
      d.plan.map(function (it) {
        return '<div class="trow" style="padding:10px 0">' + thumb(it.score, 34) + '<div class="grow"><div class="ellipsis" style="font-size:14px">' + esc(dishName(it)) + '</div><div class="tiny">' + t(it.slot) + (it.grams ? ' \u00b7 ' + it.grams + ' g' : '') + '</div></div>' +
          (det() ? '<span class="cap num">' + nf(it.kcal) + '</span>' : '') + '<button class="btn sm" data-act="plog" data-v="' + it.id + '">' + ic('check', 13) + t('log_planned') + '</button></div>';
      }).join('') + '</div></div>' : '') +
    wellnessCard(d) +
    '<button class="card c12 tap between wrapx" data-act="go-trends"><div class="row"><div class="ic tint-sky">' + ic('scale') + '</div>' +
    '<div><h3>' + t('weight') + '</h3><div class="cap">' + (wCur == null ? t('no_weight') : det() ? f1(wCur) + ' ' + t('kg') + (wStart != null && w.length > 1 ? ' \u00b7 ' + t('since_start', { d: (wCur - wStart > 0 ? '+' : '') + f1(wCur - wStart) }) : '') : t('trending', { dir: wCur <= wStart ? t('down') : t('up') })) + '</div></div></div>' +
    '<div class="row" style="gap:20px">' + (wProg != null ? '<div style="width:200px" class="hide-sm"><div class="bar"><i style="width:' + (wProg * 100) + '%;background:var(--good)"></i></div><div class="tiny" style="margin-top:6px">' + t('to_goal', { p: Math.round(wProg * 100) }) + '</div></div>' : '') + ic('chev', 16) + '</div></button>' +
    '</div></div></div>';
}

function questsCard(d) {
  if (!d.game) return '';
  var q = d.game.quests, done = q.filter(function (x) { return x.done; }).length;
  return '<div class="card c12"><div class="between wrapx" style="margin-bottom:14px"><div class="row"><div class="ic tint-peach">' + ic('star') + '</div><div><h3>' + t('quests_title') + '</h3><div class="tiny">' + t('quests_sub') + '</div></div></div>' +
    '<span class="pill ' + (done === q.length ? 'good' : '') + ' num">' + done + ' / ' + q.length + '</span></div><div class="quests">' + q.map(function (x) {
      return '<div class="quest' + (x.done ? ' done' : '') + '"><span class="qcheck">' + (x.done ? ic('check', 14) : '') + '</span><span class="grow">' + t('q_' + x.id) + '</span><span class="qxp num">+' + x.xp + ' XP</span></div>';
    }).join('') + '</div></div>';
}
function nudgesHtml(d) {
  var g = d.gaps || [];
  if (!d.entries.length) return '';
  if (d.gaps_locked) return '<a class="locked" href="#/premium">' + ic('lock', 14) + '<span class="grow">' + t('locked_nudges') + '</span><span class="link">' + t('see_premium') + ic('chev', 13) + '</span></a>';
  if (!g.length) return '<div class="pill good" style="margin-top:14px">' + ic('check', 12) + t('nutrients_ok') + '</div>';
  return '<div class="col" style="gap:12px;margin-top:16px">' + g.map(function (x) {
    if (x.nutrient === 'protein') return '<div class="nudge"><div class="row" style="gap:8px"><span class="dot" style="background:var(--c-protein)"></span><b>' + t('need_protein', { n: x.need }) + '</b><span class="tiny num">' + x.have + ' / ' + x.goal + ' g</span></div>' +
      (x.ideas.length ? '<div class="tiny" style="margin:8px 0 6px">' + t('ideas_tap') + '</div><div class="row wrapx" style="gap:6px">' + x.ideas.map(function (i) {
        return '<button class="chip" data-act="idea" data-v="' + esc(i.name_en) + '">' + esc(S.lang === 'th' ? (i.name_th || i.name_en) : i.name_en) + ' <span class="tiny num">' + i.protein_g + ' g</span></button>';
      }).join('') + '</div>' : '') + '</div>';
    return '<div class="nudge"><span class="dot" style="background:var(--c-' + x.nutrient + ')"></span> ' + t('high_' + x.nutrient, { a: x.have, b: x.goal }) + '</div>';
  }).join('') + '</div>';
}
function insight() {
  var d = S.today, tot = d.totals, tg = d.targets, conds = S.me.prefs.conditions || [];
  if (!d.entries.length) return t('in_first');
  var left = d.budget - tot.kcal;
  if (left < -100) return t('in_over', { n: nf(-left) });
  var fatPct = tot.kcal ? Math.round(tot.fat_g * 9 / tot.kcal * 100) : 0;
  if (fatPct > 38) return t('in_fat', { p: fatPct });
  var expectedP = tg.protein_g * clamp(tot.kcal / tg.kcal, 0, 1);
  if (tot.protein_g < expectedP * 0.7) return t('in_protein', { p: Math.round(tot.protein_g), t: tg.protein_g });
  if (conds.indexOf('low_sodium') >= 0) return t('in_sodium');
  return t('in_good', { n: nf(left) });
}

/* ---------- Log / scan ---------- */
function mealDateField() {
  var today = nowParts().date;
  var selected = S.scan.date == null ? today : S.scan.date;
  return '<div class="field meal-date"><label for="mealdate">' + t('meal_date') + '</label>' +
    '<input class="input" id="mealdate" type="date" max="' + today + '" value="' + esc(selected) + '" required></div>';
}

function vLog() {
  var sc = S.scan, st = sc.stage;
  if (st === 'analyzing') {
    return '<div class="view wrap"><section class="hero"><div class="eyebrow">' + (sc.descr ? t('describe_title') : t('scan_meal')) + '</div><h1>' + t('analyzing') + '</h1><div class="sub">' + (sc.descr ? t('analyzing_text') : t('analyzing_sub')) + '</div></section>' +
      '<div class="grid"><div class="card c6 viewfinder" style="cursor:default">' + (sc.photo ? '<img src="' + sc.photo + '" alt="">' : '') +
      (sc.descr ? '<div style="position:relative;max-width:80%;font-family:var(--f-display);font-size:24px;font-weight:600;letter-spacing:-.02em;text-align:center;color:#fff">\u201c' + esc(sc.descr) + '\u201d</div>' : '') + '<div class="scanline"></div></div>' +
      '<div class="card c6 pad-lg"><div class="shim" style="height:26px;width:70%;margin-bottom:12px"></div><div class="shim" style="height:18px;width:45%;margin-bottom:28px"></div>' +
      [0, 1, 2, 3].map(function () { return '<div class="shim" style="height:16px;margin-bottom:16px"></div>'; }).join('') + '</div></div></div>';
  }
  if (st === 'review') return vReview();
  var avail = S.me.scan_available;
  return '<div class="view wrap"><section class="hero"><div class="eyebrow">' + t('scan_meal') + '</div><h1>' + t('point_shoot') + '</h1><div class="sub">' + t('scan_sub') + '</div></section>' +
    '<div class="grid">' +
    (avail
      ? '<div class="c7 col" style="gap:14px;min-width:0"><div class="card viewfinder" id="drop" aria-label="' + esc(t('drop_here')) + '"><div class="frame">' +
        ['top:0;left:0;border-top:2px solid;border-left:2px solid;border-radius:14px 0 0 0', 'top:0;right:0;border-top:2px solid;border-right:2px solid;border-radius:0 14px 0 0', 'bottom:0;left:0;border-bottom:2px solid;border-left:2px solid;border-radius:0 0 0 14px', 'bottom:0;right:0;border-bottom:2px solid;border-right:2px solid;border-radius:0 0 14px 0']
          .map(function (s) { return '<span style="' + s + '"></span>'; }).join('') +
        '<div class="msg">' + ic('cam', 30, 'rgba(255,255,255,.55)') + '<div>' + t('drop_here') + '</div></div></div></div>' +
        '<div class="row wrapx" style="gap:10px"><button class="btn lg" data-act="takephoto">' + ic('cam', 16) + t('capture') + '</button><button class="btn lg ghost" data-act="uploadphoto">' + ic('upload', 16) + t('upload_photo') + '</button></div>' + describeCard() + '</div>'
      : '') +
    '<div class="card ' + (avail ? 'c5' : 'c7') + ' pad-lg" id="searchcard">' + searchPanel() + '</div>' +
    (avail ? '' : '<div class="card w c5 row" style="align-items:flex-start;align-self:start"><div class="ic" style="color:var(--blue)">' + ic('cam') + '</div><div><h3>' + t('scan_meal') + '</h3><div class="cap" style="margin-top:4px">' + t('scan_off') + '</div></div></div>') +
    foodSearchCard() + '</div></div>';
}

function searchPanel() {
  var sc = S.scan, list = sc.results || sc.popular || [];
  return '<h3>' + t('or_search') + '</h3>' + mealDateField() + '<div class="input-wrap" style="margin:14px 0 6px"><span class="prefix">' + ic('search', 16) + '</span>' +
    '<input class="input has-prefix" id="foodq" type="search" autocomplete="off" placeholder="' + esc(t('search_ph')) + '" value="' + esc(sc.q) + '" aria-label="' + esc(t('search_dish')) + '"></div>' +
    '<div class="tiny" style="margin:10px 0 4px">' + (sc.results ? '' : t('popular')) + '</div><div id="foodres" class="list">' + foodList(list) + '</div>' +
    '<div class="hr"></div><button class="link" data-act="custom">' + ic('plus', 15) + t('add_custom') + '</button>';
}
function foodSearchCard() {
  var head = '<div class="row" style="margin-bottom:14px;align-items:flex-start"><div class="ic tint-sky">' + ic('search') + '</div><div class="grow"><h3>' + t('fs_title') +
    ' <span class="pill" style="font-size:10.5px;vertical-align:middle">' + ic('crown', 11) + t('premium') + '</span></h3><div class="tiny">' + t('fs_sub') + '</div></div></div>';
  if (!S.me.prefs.premium) return '<div class="card c12 pad-lg" id="foodsearch">' + head + '<a class="locked" href="#/premium" style="margin-top:0">' + ic('lock', 14) + '<span class="grow">' + t('fs_locked') + '</span><span class="link">' + t('see_premium') + ic('chev', 13) + '</span></a></div>';
  var F = S.fsearch || { q: '', cat: 'all', res: null }, R = F.res;
  var form = '<form class="row" id="fsform" style="gap:10px"><div class="input-wrap grow"><span class="prefix">' + ic('search', 16) + '</span><input class="input has-prefix" id="fsq" maxlength="80" autocomplete="off" placeholder="' + esc(t('fs_ph')) + '" value="' + esc(F.q) + '" aria-label="' + esc(t('fs_title')) + '"></div>' +
    '<button class="btn" type="submit"' + (R === 'loading' ? ' disabled' : '') + '>' + (R === 'loading' ? '<span class="spin"></span>' : ic('bolt', 14)) + t('fs_btn') + '</button></form>';
  var body = '';
  if (R === 'loading') body = '<div class="fs-grid" style="margin-top:16px">' + [0, 1, 2].map(function () { return '<div class="shim" style="height:150px"></div>'; }).join('') + '</div>';
  else if (R) {
    var list = R.items.map(function (f, i) { return [f, i]; }).filter(function (p) { return F.cat === 'all' || p[0].categories.indexOf(F.cat) >= 0; });
    body = '<div class="between wrapx" style="margin:16px 0 10px;gap:10px"><div class="tiny">' + t('fs_left', { k: nf(R.kcal_left), p: R.protein_left }) + ' \u00b7 ' + (R.mode === 'online' ? t('fs_online') : t('fs_table')) +
      (R.hidden_for_allergies ? ' \u00b7 <span style="color:var(--care)">' + t('fs_hidden', { n: R.hidden_for_allergies }) + '</span>' : '') + '</div></div>' +
      (R.categories.length ? segBtns('fs-cat', F.cat, [['all', t('cat_all')]].concat(R.categories.map(function (c) { return [c, t('cat_' + c)]; }))) : '') +
      (list.length ? '<div class="fs-grid" style="margin-top:14px">' + list.map(function (p) {
        var f = p[0], hits = allergyHits(f.allergens, f.name_en + ' ' + (f.name_th || ''));
        return '<div class="fs-item"><div class="between" style="align-items:flex-start;gap:8px"><div style="min-width:0"><div style="font-weight:650">' + esc(S.lang === 'th' ? (f.name_th || f.name_en) : f.name_en) + '</div>' +
          '<div class="tiny">' + esc(S.lang === 'th' ? f.name_en : (f.name_th || '')) + '</div></div><span class="pill ' + (f.fits ? 'good' : 'mod') + '" style="font-size:11px">' + t(f.fits ? 'fs_fits' : 'fs_over') + '</span></div>' +
          '<div class="tiny" style="margin-top:6px">' + esc([f.where, f.serving].filter(Boolean).join(' \u00b7 ')) + '</div>' +
          '<div class="row wrapx num" style="gap:10px;margin-top:8px;font-size:13px"><b>' + nf(f.kcal) + ' kcal</b><span>P ' + Math.round(f.protein_g) + ' g</span><span>C ' + Math.round(f.carbs_g) + ' g</span><span>F ' + Math.round(f.fat_g) + ' g</span>' + (f.sodium_mg != null ? '<span>Na ' + nf(f.sodium_mg) + ' mg</span>' : '') + '</div>' +
          (f.categories.length ? '<div class="row wrapx" style="gap:5px;margin-top:8px">' + f.categories.map(function (c) { return '<span class="pill blue" style="font-size:11px">' + t('cat_' + c) + '</span>'; }).join('') + '</div>' : '') +
          (f.why ? '<div class="cap" style="margin-top:8px">' + esc(f.why) + '</div>' : '') +
          (f.allergens.length ? '<div class="tiny" style="margin-top:6px' + (hits.length ? ';color:var(--care)' : '') + '">' + esc(t('may_contain', { list: f.allergens.map(function (a) { return t('al_' + a); }).join(', ') })) + '</div>' : '') +
          '<div class="between" style="margin-top:12px"><button class="btn sm" data-act="fs-add" data-v="' + p[1] + '">' + ic('plus', 13) + t('fs_add') + '</button>' +
          (f.source_url ? '<a class="link" style="font-size:12.5px" href="' + esc(f.source_url) + '" target="_blank" rel="noopener noreferrer">' + t('fs_source') + ' \u2197</a>' : '') + '</div></div>';
      }).join('') + '</div>' : '<div class="cap" style="margin-top:14px">' + t('fs_none') + '</div>');
  }
  return '<div class="card c12 pad-lg" id="foodsearch">' + head + form + body + '</div>';
}
function describeCard() {
  return '<form class="card" id="describeform"><div class="row" style="margin-bottom:14px"><div class="ic tint-violet">' + ic('edit') + '</div><div><h3>' + t('describe_title') + '</h3><div class="tiny">' + t('describe_sub') + '</div></div></div>' +
    '<div class="row" style="gap:10px"><input class="input grow" id="mealtext" maxlength="300" autocomplete="off" placeholder="' + esc(t('describe_ph')) + '" aria-label="' + esc(t('describe_title')) + '" value="' + esc(S.scan.draft || '') + '">' +
    '<button class="btn" type="submit">' + ic('bolt', 14) + t('describe_btn') + '</button></div></form>';
}
function foodList(list) {
  if (!list.length) return '<div class="cap" style="padding:14px 0">' + t('no_results') + '</div>' +
    (S.me && S.me.scan_available && S.scan.q.trim().length >= 2 ? '<button class="btn sm" data-act="describe-q">' + ic('bolt', 13) + esc(t('est_with_ai', { q: S.scan.q.trim() })) + '</button>' : '');
  return list.map(function (d, i) {
    return '<button class="trow pickrow" style="border-radius:12px;padding:10px 8px" data-act="pickfood" data-i="' + i + '">' +
      thumb(null, 36) + '<div class="grow"><div class="ellipsis" style="font-size:14px">' + esc(dishName(d)) + '</div><div class="tiny ellipsis">' + esc(dishAlt(d)) +
      (det() ? (dishAlt(d) ? ' \u00b7 ' : '') + nf(d.per_100g.kcal) + ' kcal ' + t('per100') : '') + '</div></div>' + ic('plus', 16) + '</button>';
  }).join('');
}

function plateTotals() {
  var tt = { kcal: 0, protein_g: 0, carbs_g: 0, fat_g: 0 };
  S.scan.items.forEach(function (it) { var f = itemFactor(it); ['kcal', 'protein_g', 'carbs_g', 'fat_g'].forEach(function (k) { tt[k] += it.base[k] * f; }); });
  return tt;
}
function itemFactor(it) { return it.base.grams ? it.grams / it.base.grams : it.pct / 100; }
function vReview() {
  var sc = S.scan, tt = plateTotals(), tg = S.today ? S.today.targets.kcal : S.me.targets.kcal;
  var score = mealScore(tt.kcal, tt.protein_g, tt.carbs_g, tt.fat_g, tg), col = bc(score);
  var title = sc.items.length ? dishName(sc.items[0]) + (sc.items.length > 1 ? ' +' + (sc.items.length - 1) : '') : t('your_plate');
  var eyebrow = sc.confidence ? (sc.descr ? t('from_text') : t('detected')) + ' \u00b7 ' + t('confidence', { c: t('conf_' + sc.confidence) }) : t('your_plate');
  return '<div class="view wrap"><section class="hero" style="padding-bottom:20px"><div class="eyebrow">' + eyebrow + '</div><h1>' + esc(title) + '</h1>' +
    (sc.items.length && dishAlt(sc.items[0]) ? '<div class="sub">' + esc(dishAlt(sc.items[0])) + '</div>' : '') + '</section>' +
    allergyBanner(sc.items) +
    '<div class="grid"><div class="card c5 pad-lg col" style="align-items:center;justify-content:center;text-align:center">' +
    (sc.photo ? '<img class="photo-sm" src="' + sc.photo + '" alt="" style="margin-bottom:6px">' : '') +
    ring(180, 14, score / 100, col, '<div class="num" id="pscore" style="font-size:54px;font-weight:700;letter-spacing:-.05em;color:' + col + ';line-height:1">' + score + '</div><div class="tiny" style="margin-top:4px">' + t('gindee_score') + '</div>', t('gindee_score')) +
    '<div id="plabel"><span class="pill ' + bk(score) + '">' + bl(score) + '</span></div>' +
    (sc.notes ? '<div class="cap" style="max-width:320px">' + esc(sc.notes) + '</div>' : '') +
    '<div class="tiny" style="max-width:300px">' + ic('info', 12) + ' ' + t('disclaimer') + '</div></div>' +

    '<div class="card c7 pad-lg"><h3>' + t('your_plate') + '</h3><div class="cap" style="margin-bottom:22px">' + t('plate_sub') + '</div>' +
    (sc.items.length ? sc.items.map(function (it, i) {
      var f = itemFactor(it), max = Math.max(600, Math.round((it.base.grams || 100) * 2.5 / 10) * 10);
      return '<div style="margin-bottom:22px"><div class="between" style="margin-bottom:6px"><div class="grow"><div style="font-size:15px;font-weight:500" class="ellipsis">' + esc(dishName(it)) + '</div>' +
        (it.catalog_match === false ? '<div class="tiny" style="color:var(--warn)">' + esc(t('catalog_unmatched')) + '</div>' : '') +
        '<div class="tiny">' + t(it.source === 'thai_table' ? 'src_table' : it.source === 'ai_estimate' ? 'src_ai' : 'src_manual') + '</div></div>' +
        (det() ? '<span class="cap num" data-k="' + i + '">' + nf(it.base.kcal * f) + ' kcal</span>' : '') +
        '<button class="iconbtn danger" data-act="rmitem" data-i="' + i + '" aria-label="' + esc(t('remove') + ' ' + dishName(it)) + '">' + ic('x', 15) + '</button></div>' +
        (it.base.grams
          ? '<div class="row" style="gap:16px"><input class="sl" type="range" min="0" max="' + max + '" step="10" value="' + it.grams + '" data-sl="' + i + '" aria-label="' + esc(dishName(it)) + ' grams"><span class="cap num" style="width:56px;text-align:right" data-p="' + i + '">' + it.grams + ' g</span></div>'
          : '<div class="row" style="gap:16px"><input class="sl" type="range" min="0" max="200" step="5" value="' + it.pct + '" data-sl="' + i + '" aria-label="' + esc(dishName(it)) + ' portion"><span class="cap num" style="width:56px;text-align:right" data-p="' + i + '">' + it.pct + '%</span></div>') +
        '</div>';
    }).join('') : '<div class="cap">' + t('empty_plate') + '</div>') +
    '<button class="link" data-act="go-search" style="margin-top:2px">' + ic('plus', 15) + t('add_more') + '</button>' +
    '<div class="hr"></div><div class="between"><span style="font-size:17px;font-weight:500">' + t('total') + '</span><span class="num" style="font-size:30px;font-weight:700;letter-spacing:-.04em" id="ptot">' + (det() ? nf(tt.kcal) + ' kcal' : bl(score)) + '</span></div>' +
    (det() ? '<div class="row wrapx tiny num" id="pmac" style="gap:14px;margin-top:6px;justify-content:flex-end">' + macroLine(tt) + '</div>' : '') +
    '<div class="hr"></div><div class="lbl" style="margin-bottom:10px">' + t('log_as') + '</div>' +
    segBtns('slot', sc.slot, ['breakfast', 'lunch', 'dinner', 'snack'].map(function (s) { return [s, t(s)]; }), true) +
    mealDateField() +
    '<div class="row wrapx" style="gap:12px;margin-top:26px"><button class="btn lg" data-act="savemeal"' + (sc.items.length && !S.busy ? '' : ' disabled') + '>' + (S.busy ? '<span class="spin"></span>' : ic('check', 16)) + t('save_meal') + '</button>' +
    '<button class="btn lg ghost" data-act="rescan">' + t('scan_again') + '</button></div></div>' +
    (sc.items.length ? coachCard() : '') + '</div></div>';
}
var SWAP_METRICS = [['kcal', 'calories', 'kcal', 6000], ['protein_g', 'protein', 'g', 500],
  ['carbs_g', 'carbs', 'g', 1000], ['fat_g', 'fat', 'g', 500]];

function foodSwap(items, goal, conditions) {
  var chickenBasil = items.findIndex(function (item) {
    var name = (item.name_en || '') + ' ' + (item.name_th || '');
    return /(?:kra\s*pao|krapao|krapow|kaprao|กะเพรา|กระเพรา)/i.test(name) && /(?:chicken|ไก่)/i.test(name);
  });
  var padThai = goal === 'sodium' ? items.findIndex(function (item) {
    return /(?:(?:pad|phad|phat)[ -]*thai|ผัดไทย)/i.test((item.name_en || '') + ' ' + (item.name_th || ''));
  }) : -1;
  var index = padThai >= 0 ? padThai : Math.max(0, chickenBasil);
  var item = items[index];
  var extraChicken = goal === 'protein' && chickenBasil >= 0 &&
    !conditions.some(function (condition) { return ['vegetarian', 'halal', 'allergies', 'kidney_friendly'].includes(condition); });
  var namedSauce = goal === 'sodium' && chickenBasil >= 0 &&
    !conditions.some(function (condition) { return ['vegetarian', 'allergies', 'halal'].includes(condition); });
  var kind = goal === 'sodium' ? (padThai >= 0 ? 'pad_thai' : namedSauce ? 'fish' : 'sauce') :
    (extraChicken ? 'chicken' : 'custom');
  var values = {};
  SWAP_METRICS.forEach(function (metric) { values[metric[0]] = item[metric[0]]; });
  if (extraChicken) {
    // USDA SR 28, NDB 05064: 40 g cooked skinless chicken breast, rounded.
    values.kcal += 66; values.protein_g += 12.4; values.fat_g += 1.4;
  }
  if (kind === 'pad_thai') {
    // Thai Kitchen Original Pad Thai Sauce, Canadian label, per 4 tbsp:
    // https://www.clubhouse.ca/en-ca/thai-kitchen/products/pastes-dips-and-sauces/original-pad-thai-sauce
    var tablespoon = { kcal: 40, protein_g: .25, carbs_g: 9, fat_g: .25 };
    SWAP_METRICS.forEach(function (metric) {
      var key = metric[0];
      values[key] = Math.round((values[key] - tablespoon[key]) * 10) / 10;
    });
  }
  var needsValues = ['custom', 'fish', 'sauce'].includes(kind) || SWAP_METRICS.some(function (metric) {
    return values[metric[0]] < 0 || values[metric[0]] > metric[3];
  });
  return { index: index, item: item, kind: kind, values: values, needsValues: needsValues };
}

function swapContext(items) {
  var prefs = S.me.prefs, sc = S.scan;
  var conditions = (prefs.conditions || []).concat((prefs.allergies || []).length ? ['allergies'] : []);
  var goal = sc.swapGoal || (conditions.includes('high_protein') && !conditions.includes('low_sodium') ? 'protein' : 'sodium');
  return { goal: goal, swap: foodSwap(items, goal, conditions) };
}

function swapPreview() {
  var items = plateItemsPayload(), sc = S.scan, ctx = swapContext(items), swap = ctx.swap, kind = swap.kind;
  return '<section class="swap-preview" aria-label="' + esc(t('food_swaps')) + '">' +
    '<div class="between wrapx swap-heading"><h4>' + t('food_swaps') + '</h4>' +
    segBtns('swap-goal', ctx.goal, [['sodium', t('swap_sodium')], ['protein', t('swap_protein')]]) + '</div>' +
    '<div class="tiny">' + esc(dishName(swap.item)) + '</div>' +
    '<div class="swap-idea"><strong>' + t('swap_' + kind) + '</strong><div class="cap">' + t('swap_benefit_' + kind) + '</div>' +
    '<div class="tiny swap-phrase">' + t('swap_order') + '</div><div lang="th">' + t('swap_phrase_' + kind) + '</div></div>' +
    '<table class="swap-nutrition"><caption class="tiny">' + t('swap_estimates') + '</caption><thead><tr><th scope="col">' +
    t('swap_nutrient') + '</th><th scope="col">' + t('swap_original') + '</th><th scope="col">' + t('swap_modified') +
    '</th></tr></thead><tbody>' + SWAP_METRICS.map(function (metric) {
      var key = metric[0], label = t(metric[1]), unit = metric[2], draft = sc.swapDraft || {};
      var after = swap.needsValues
        ? '<input class="input num" type="number" step="0.1" min="0" max="' + metric[3] + '" data-swap-metric="' + key +
          '" aria-label="' + esc(label + ' (' + unit + ')') + '" value="' + esc(draft[key]) + '" required>'
        : '~' + swap.values[key].toLocaleString(S.lang === 'th' ? 'th-TH' : 'en-GB', { maximumFractionDigits: 1 }) + ' ' + unit;
      return '<tr><th scope="row">' + label + '</th><td>~' +
        swap.item[key].toLocaleString(S.lang === 'th' ? 'th-TH' : 'en-GB', { maximumFractionDigits: 1 }) + ' ' + unit +
        '</td><td>' + after + '</td></tr>';
    }).join('') + '</tbody></table><p class="tiny">' + t('swap_note_' + kind) +
    (swap.needsValues && kind !== 'custom' ? ' ' + t('swap_note_custom') : '') + '</p>' +
    '<div class="row wrapx swap-actions"><button type="button" class="btn ghost" data-act="savemeal"' + (S.busy ? ' disabled' : '') +
    '>' + t('swap_log_original') + '</button><button type="button" class="btn" data-act="savemeal" data-v="swap"' + (S.busy ? ' disabled' : '') +
    '>' + t('swap_log_modified') + '</button></div></section>';
}

function plateWithSwap(items) {
  var swap = swapContext(items).swap, values = swap.values;
  if (swap.needsValues) {
    values = {};
    for (var metric of SWAP_METRICS) {
      var field = document.querySelector('[data-swap-metric="' + metric[0] + '"]');
      if (!field || !field.reportValidity()) return null;
      values[metric[0]] = field.valueAsNumber;
    }
  }
  var item = swap.item;
  var suffixEn = { fish: 'less fish sauce', sauce: 'less sauce', pad_thai: 'less Pad Thai sauce', chicken: 'extra chicken', custom: 'with added protein' }[swap.kind];
  var suffixTh = { fish: 'น้ำปลาน้อย', sauce: 'ซอสน้อย', pad_thai: 'ซอสผัดไทยน้อย', chicken: 'เพิ่มไก่', custom: 'เพิ่มโปรตีน' }[swap.kind];
  function withSuffix(name, suffix) { return Array.from(name).slice(0, 117 - suffix.length).join('') + ' (' + suffix + ')'; }
  return items.map(function (entry, index) {
    if (index !== swap.index) return entry;
    return Object.assign({}, item, values, {
      name_en: withSuffix(item.name_en, /[\u0e00-\u0e7f]/.test(item.name_en) ? suffixTh : suffixEn),
      name_th: item.name_th ? withSuffix(item.name_th, suffixTh) : null,
      grams: swap.kind === 'chicken' && item.grams != null && item.grams + 40 <= 5000 ? item.grams + 40 :
        swap.kind === 'custom' || swap.kind === 'chicken' || swap.kind === 'pad_thai' ? null : item.grams,
      source: 'manual'
    });
  });
}

function coachCard() {
  var sc = S.scan, c = sc.coach;
  var head = '<div class="between wrapx swap-heading"><div class="row"><div class="ic tint-mint">' + ic('bolt') +
    '</div><div><h3>' + t('coach_title') + '</h3><div class="tiny">' + t('coach_sub') + '</div></div></div>';
  if (!sc.swapsOpen) return '<div class="card c12">' + head +
    '<button type="button" class="btn" data-act="coach">' + t('coach_btn') + '</button></div></div>';
  return '<div class="card c12">' + head + '</div><div id="swap-preview">' + swapPreview() +
    '</div><div id="coach-details">' + coachDetails(c) + '</div></div>';
}

function refreshCoachDetails() {
  var details = document.getElementById('coach-details');
  if (details) details.innerHTML = coachDetails(S.scan.coach);
}

function coachDetails(c) {
  if (c === 'loading') return '<div class="shim" style="height:16px;margin-top:14px"></div>';
  if (!c) return '';
  var lvl = c.sodium_level ? ' <span class="pill ' + (c.sodium_level === 'high' ? 'care' : c.sodium_level === 'moderate' ? 'mod' : 'good') + '" style="font-size:11px">' + t('lvl_' + c.sodium_level) + '</span>' : '';
  return '<div class="hr"></div><button class="btn sm ghost" data-act="coach">' + t('refresh_tips') + '</button>' +
    (c.feedback ? '<div style="font-size:16px;line-height:1.55;margin-bottom:18px">' + esc(c.feedback) + '</div>' : '') +
    '<div class="grid" style="margin:0">' +
    (c.swaps.length ? '<div class="c7"><div class="lbl" style="margin-bottom:6px">' + t('swaps') + '</div><div class="list">' + c.swaps.map(function (s) {
      return '<div class="trow" style="align-items:flex-start"><div class="ic tint-sky" style="width:34px;height:34px">' + ic('shuffle', 15) + '</div><div class="grow"><div style="font-size:14.5px"><span class="muted">' + esc(s.current) + '</span> \u2192 <b style="font-weight:600">' + esc(s.alternative) + '</b></div>' +
        (s.benefit ? '<div class="tiny" style="margin-top:2px">' + esc(s.benefit) + '</div>' : '') + '</div>' +
        (s.kcal_change ? '<span class="pill ' + (s.kcal_change < 0 ? 'good' : 'mod') + ' num">' + (s.kcal_change > 0 ? '+' : '') + nf(s.kcal_change) + ' kcal</span>' : '') + '</div>';
    }).join('') + '</div>' + (c.kcal_after_swaps != null ? '<div class="cap num" style="margin-top:10px;color:var(--good);font-weight:600">' + t('with_swaps', { a: nf(c.kcal_after_swaps), b: nf(c.meal_kcal) }) + '</div>' : '') + '</div>' : '') +
    '<div class="' + (c.swaps.length ? 'c5' : 'c12') + ' col" style="gap:12px">' +
    (c.sodium_mg != null || c.fibre_g != null ? '<div class="row wrapx" style="gap:10px">' +
      (c.sodium_mg != null ? '<div class="tile" style="flex:1;min-width:120px;padding:14px 16px;box-shadow:none;background:var(--hover)"><div class="l">' + t('sodium') + lvl + '</div><div class="n num" style="font-size:24px">~' + nf(c.sodium_mg) + '<span class="tiny"> mg</span></div></div>' : '') +
      (c.fibre_g != null ? '<div class="tile" style="flex:1;min-width:120px;padding:14px 16px;box-shadow:none;background:var(--hover)"><div class="l">' + t('fibre') + '</div><div class="n num" style="font-size:24px">~' + f1(c.fibre_g) + '<span class="tiny"> g</span></div></div>' : '') + '</div>' : '') +
    (c.next_meal ? '<div><div class="lbl">' + t('next_meal') + '</div><div style="margin-top:4px">' + esc(c.next_meal) + '</div></div>' : '') +
    (c.tip ? '<div><div class="lbl">' + t('one_tip') + '</div><div style="margin-top:4px">' + esc(c.tip) + '</div></div>' : '') +
    '<div class="tiny">' + ic('info', 12) + ' ' + t('ai_est') + '</div></div></div>';
}
function allergyBanner(items) {
  var hits = [];
  items.forEach(function (it) { allergyHits(it.allergens, (it.name_en || '') + ' ' + (it.name_th || '')).forEach(function (h) { if (hits.indexOf(h) < 0) hits.push(h); }); });
  return hits.length ? '<div class="allergy-alert" role="alert">' + ic('info', 18) + '<span>' + esc(t('allergy_alert', { list: hits.join(', ') })) + '</span></div>' : '';
}
function macroLine(tt) {
  return '<span><span class="dot" style="background:var(--c-protein);width:7px;height:7px"></span> P ' + Math.round(tt.protein_g) + ' g</span>' +
    '<span><span class="dot" style="background:var(--c-carbs);width:7px;height:7px"></span> C ' + Math.round(tt.carbs_g) + ' g</span>' +
    '<span><span class="dot" style="background:var(--c-fat);width:7px;height:7px"></span> F ' + Math.round(tt.fat_g) + ' g</span>';
}

/* ---------- Diary ---------- */
function dayHeader(d) {
  var today = S.today ? S.today.date : d.date;
  return '<div class="card w c12 dayhead" id="day"><div class="between wrapx" style="gap:16px">' +
    '<div style="min-width:0"><div class="eyebrow-s">' + (d.is_today ? t('today') : t('selected_day')) + '</div><h2 style="font-size:30px;margin:2px 0 0">' + esc(fmtDate(d.date)) + '</h2>' +
    '<div class="row wrapx" style="gap:8px;margin-top:10px"><span class="pill">' + t('meals_logged', { n: d.entries.length }) + '</span>' +
    (det() ? '<span class="pill num">' + t('of_kcal', { a: nf(d.totals.kcal), b: nf(d.budget) }) + '</span>' : '') +
    (d.score != null ? '<span class="pill ' + bk(d.score) + '">' + t('score') + ' ' + (det() ? d.score : bl(d.score)) + '</span>' : '') + '</div></div>' +
    '<div class="row" style="gap:6px">' +
    '<button class="iconbtn" data-act="day" data-v="-1" aria-label="' + esc(t('prev_day')) + '">' + ic('chevl', 18) + '</button>' +
    (d.date === today ? '' : '<button class="btn sm ghost" data-act="day" data-v="0">' + t('jump_today') + '</button>') +
    '<button class="iconbtn" data-act="day" data-v="1" aria-label="' + esc(t('next_day')) + '"' + (d.date >= today ? ' disabled style="opacity:.3"' : '') + '>' + ic('chev', 18) + '</button></div></div></div>';
}
function dayDetail(d) {
  var slots = ['breakfast', 'lunch', 'dinner', 'snack'], tg = d.targets;
  return dayHeader(d) + slots.map(function (sl) {
      var ms = d.entries.filter(function (m) { return m.slot === sl; }), sk = ms.reduce(function (a, m) { return a + m.kcal; }, 0);
      return '<div class="card c6"><div class="between" style="margin-bottom:' + (ms.length ? '6px' : '10px') + '"><h3>' + t(sl) + '</h3>' + (ms.length && det() ? '<span class="cap num">' + nf(sk) + ' kcal</span>' : '') + '</div>' +
        (ms.length ? '<div class="list">' + ms.map(function (m) {
          return '<div class="trow">' + photoThumb(m, 44) + '<div class="grow"><div class="ellipsis" style="font-size:15px">' + esc(dishName(m)) + '</div><div class="tiny ellipsis">' +
            (dishAlt(m) ? esc(dishAlt(m)) + ' · ' : '') + esc(m.time) + (det() && m.grams ? ' · ' + m.grams + ' g' : '') + '</div></div>' +
            (det() ? '<div style="text-align:right" class="num"><div>' + nf(m.kcal) + '</div><div class="tiny">kcal</div></div>' : '') + scorePill(m.score) +
            '<button class="iconbtn danger" data-act="delmeal" data-v="' + m.id + '" aria-label="' + esc(t('remove') + ' ' + dishName(m)) + '">' + ic('x', 14) + '</button></div>';
        }).join('') + '</div>' : '') +
        '<button class="link diary-add-meal" data-act="go-scan" data-date="' + esc(d.date) + '" data-slot="' + sl + '">' +
        ic('plus', 15) + t('add_a_meal') + '</button></div>';
    }).join('') +
    '<div class="card c12"><div class="between" style="margin-bottom:6px"><h3>' + t('exercise') + '</h3>' + (d.exercise.items.length && det() ? '<span class="cap num" style="color:var(--good)">−' + nf(d.exercise.kcal) + ' kcal · +' + nf(d.exercise.earned) + ' ' + t('to_budget') + '</span>' : '') + '</div>' +
    (d.exercise.items.length ? '<div class="list">' + d.exercise.items.map(exRow).join('') + '</div>' : (d.is_today ? '<button class="link" data-act="logex">' + ic('plus', 15) + t('log_exercise') + '</button>' : '<div class="tiny">—</div>')) + '</div>' +
    '<div class="card w c12 pad-lg"><h3 style="margin-bottom:20px">' + t('daily_totals') + '</h3>' +
    (det() ? '<div class="row wrapx" style="gap:0">' + [[t('calories'), nf(d.totals.kcal), nf(d.budget) + ' kcal'], [t('protein'), Math.round(d.totals.protein_g) + ' g', tg.protein_g + ' g'], [t('carbs'), Math.round(d.totals.carbs_g) + ' g', tg.carbs_g + ' g'], [t('fat'), Math.round(d.totals.fat_g) + ' g', tg.fat_g + ' g'], [t('score'), d.score == null ? '—' : d.score, bl(d.score)]]
      .map(function (r, i) { return '<div style="flex:1 1 110px;text-align:center;padding:8px 0;' + (i ? 'border-left:1px solid var(--line-soft)' : '') + '"><div class="num" style="font-size:26px;font-weight:600;letter-spacing:-.03em;' + (i === 4 ? 'color:' + bc(d.score) : '') + '">' + r[1] + '</div><div class="tiny">' + (i === 4 ? r[2] : '/ ' + r[2]) + '</div><div class="cap" style="margin-top:4px">' + r[0] + '</div></div>'; }).join('') + '</div>'
      : '<div class="row wrapx" style="gap:10px">' + d.entries.map(function (m) { return '<span class="dot" style="width:16px;height:16px;background:' + bc(m.score) + '"></span>'; }).join('') + '<span class="cap" style="margin-left:8px">' + (d.score == null ? '' : t('today_reads', { s: bl(d.score).toLowerCase() })) + '</span></div>') +
    '</div>';
}

/* ---------- History (overview + selected day + body stats) ---------- */
function barChart(days, target, sel) {
  var W = 640, H = 200, n = days.length, mx = Math.max(target * 1.25, Math.max.apply(null, days.map(function (d) { return d.kcal; })) * 1.08, 100);
  var bw = W / n, gap = n > 14 ? 3 : 10;
  function y(v) { return H - v / mx * H; }
  var labelsEvery = n > 14 ? 5 : 1;
  var bwid = Math.min(bw - gap, n > 14 ? 14 : 32), rx = (bwid / 2).toFixed(1);
  return '<svg class="chart" viewBox="-6 -10 ' + (W + 12) + ' ' + (H + 36) + '" style="width:100%;display:block" aria-label="' + esc(t('calories')) + '">' +
    '<defs><linearGradient id="gEat" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#7BE38C"/><stop offset="1" stop-color="#10A452"/></linearGradient>' +
    '<linearGradient id="gSel" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#C6F25E"/><stop offset="1" stop-color="#3BE07A"/></linearGradient>' +
    '<linearGradient id="gOver" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FF9C8F"/><stop offset="1" stop-color="#E0483B"/></linearGradient></defs>' +
    days.map(function (d, i) {
      var x = i * bw + (bw - bwid) / 2, h = d.kcal ? Math.max(bwid, H - y(d.kcal)) : 0, on = d.date === sel;
      var c = d.kcal > target * 1.1 ? 'url(#gOver)' : on ? 'url(#gSel)' : 'url(#gEat)';
      var label = fmtDate(d.date, { weekday: 'short', day: 'numeric', month: 'short' }) + ': ' + nf(d.kcal) + ' kcal';
      return '<rect class="track" x="' + x.toFixed(1) + '" y="0" width="' + bwid.toFixed(1) + '" height="' + H + '" rx="' + rx + '"' + (on ? ' style="fill:var(--accent-soft)"' : '') + '/>' +
        (h ? '<rect class="bar-r" x="' + x.toFixed(1) + '" y="' + (H - h).toFixed(1) + '" width="' + bwid.toFixed(1) + '" height="' + h.toFixed(1) + '" rx="' + rx + '" fill="' + c + '"' + (on ? ' style="filter:drop-shadow(0 6px 10px rgba(59,224,122,.45))"' : '') + '/>' : '') +
        (i % labelsEvery === 0 || i === n - 1 || on ? '<text x="' + (x + bwid / 2).toFixed(1) + '" y="' + (H + 20) + '" text-anchor="middle"' + (on ? ' style="fill:var(--ink);font-weight:700"' : '') + '>' + esc(n > 14 ? fmtDate(d.date, { day: 'numeric', month: 'short' }) : fmtDate(d.date, { weekday: 'short' })) + '</text>' : '') +
        '<rect class="hit" x="' + (i * bw).toFixed(1) + '" y="-10" width="' + bw.toFixed(1) + '" height="' + (H + 36) + '" data-act="pickday" data-v="' + d.date + '" role="button" tabindex="0" aria-pressed="' + on + '" aria-label="' + esc(label) + '"><title>' + esc(label) + '</title></rect>';
    }).join('') +
    '<line x1="0" x2="' + W + '" y1="' + y(target).toFixed(1) + '" y2="' + y(target).toFixed(1) + '" stroke="var(--ink)" stroke-opacity=".35" stroke-width="1.5" stroke-dasharray="4 6" pointer-events="none"/>' +
    '<text x="' + W + '" y="' + (y(target) - 7).toFixed(1) + '" text-anchor="end" style="fill:var(--ink2);font-weight:600" pointer-events="none">' + esc(t('target')) + ' ' + nf(target) + '</text></svg>';
}
var HISTORY_MACROS = ['protein', 'carbs', 'fat'];

function macroWeek(days, targets) {
  var macro = S.macro, compare = macro === 'all';
  var names = compare ? HISTORY_MACROS : [macro];
  var goal = compare ? 0 : targets[macro + '_g'];
  var series = names.map(function (name) {
    return { name: name, points: days.map(function (day) { return day.meals ? day[name + '_g'] : null; }) };
  });
  var selected = days.findIndex(function (day) { return day.date === S.macroDate; });
  if (selected < 0) selected = days.length - 1;
  var activeDay = days[selected];
  var peak = Math.max(goal, 1, ...series.flatMap(function (item) { return item.points; }));
  var tickSize = Math.max(5, Math.ceil(peak / 20) * 5);
  var max = tickSize * 4;
  var left = 16, right = 579, top = 12, bottom = 161;
  var dayWidth = 602 / days.length;
  function x(i) { return (i + .5) * dayWidth; }
  function y(grams) { return bottom - (grams / max) * (bottom - top); }
  function reading(grams) {
    return t('macro_grams', { n: grams.toLocaleString(S.lang === 'th' ? 'th-TH' : 'en-GB', { maximumFractionDigits: 1 }) });
  }

  var grid = [0, 1, 2, 3, 4].map(function (i) {
    var grams = i * tickSize, row = y(grams);
    return '<line class="macro-grid" x1="' + left + '" x2="' + right + '" y1="' + row + '" y2="' + row + '"/>' +
      '<text x="590" y="' + (row + 4) + '">' + esc(nf(grams)) + '</text>';
  }).join('');
  var trend = series.map(function (item) {
    // Missing dates break the line. An explicitly logged zero still appears.
    var runs = [], run = [];
    var dots = item.points.map(function (grams, i) {
      if (grams == null) { run = []; return ''; }
      if (!run.length) runs.push(run);
      run.push([x(i), y(grams)]);
      return '<circle class="macro-point" cx="' + x(i) + '" cy="' + y(grams) + '" r="' + (i === selected ? 6 : 3.5) + '"/>';
    }).join('');
    var lines = runs.map(function (segment) {
      if (segment.length < 2) return '';
      var line = 'M' + segment.join('L');
      var area = compare ? '' : '<path d="' + line + 'L' + segment[segment.length - 1][0] + ',' +
        bottom + 'H' + segment[0][0] + 'Z" fill="url(#macroWeekFill)"/>';
      return area + '<path class="macro-line" d="' + line + '"/>';
    }).join('');
    return '<g style="color:var(--c-' + item.name + ')">' + lines + dots + '</g>';
  }).join('');

  var chart = '<svg class="chart macro-plot" viewBox="0 0 640 173" aria-hidden="true">' +
    (compare ? '' : '<defs><linearGradient id="macroWeekFill" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".31"/><stop offset="1" stop-color="currentColor" stop-opacity=".04"/></linearGradient></defs>') + grid +
    (compare ? '' : '<line class="macro-target" x1="' + left + '" x2="' + right + '" y1="' + y(goal) + '" y2="' + y(goal) + '"/>') +
    '<line class="macro-guide" x1="' + x(selected) + '" x2="' + x(selected) + '" y1="' + top + '" y2="' + bottom + '"/>' + trend + '</svg>';

  var dayButtons = days.map(function (day, i) {
    var date = fmtDate(day.date, { weekday: 'short', day: 'numeric', month: 'short' });
    var values = day.meals ? series.map(function (item) {
      return (compare ? t(item.name) + ' ' : '') + reading(item.points[i]);
    }).join(' · ') : t('macro_empty');
    return '<button type="button" data-act="macro-day" data-v="' + day.date + '" aria-pressed="' + (i === selected) +
      '" aria-label="' + esc(date + ' · ' + values) + '"><span>' + esc(fmtDate(day.date, { weekday: 'short' })) +
      '</span><span>' + esc(fmtDate(day.date, { day: 'numeric' })) + '</span></button>';
  }).join('');

  var summary = compare ? '<div class="legend macro-comparison">' + series.map(function (item) {
    var value = item.points[selected];
    return '<span><i class="macro-key" style="--macro-color:var(--c-' + item.name + ')"></i>' + t(item.name) +
      ' <b class="num">' + (value == null ? '—' : esc(reading(value))) + '</b></span>';
  }).join('') + '</div>' : '<strong class="num">' + (activeDay.meals ? esc(reading(series[0].points[selected])) : '—') + '</strong>';

  return '<section class="card c12 pad-lg macro-week" aria-labelledby="macro-week-title"' +
    (compare ? '' : ' style="--macro-color:var(--c-' + macro + ')"') + '>' +
    '<div class="between wrapx macro-head"><h3 id="macro-week-title">' + t('macro_week') + '</h3>' +
    segBtns('macro', macro, [['all', t('macro_all')]].concat(HISTORY_MACROS.map(function (name) { return [name, t(name)]; }))) + '</div>' +
    '<div class="between wrapx macro-summary"><div aria-live="polite"><div class="tiny">' +
    esc(fmtDate(activeDay.date, { weekday: 'long', day: 'numeric', month: 'short' })) + '</div>' + summary +
    (activeDay.meals ? '' : '<span class="tiny">' + t('macro_empty') + '</span>') + '</div>' +
    (compare ? '' : '<div class="legend"><span><i class="macro-key"></i>' + t('macro_logged') +
      '</span><span><i class="macro-key goal"></i>' + t('macro_target') + ' · ' + t('macro_goal', { n: nf(goal) }) + '</span></div>') +
    '</div>' + chart + '<div class="macro-days">' + dayButtons + '</div></section>';
}

function weightChart(items, goal) {
  var W = 640, H = 200, vals = items.map(function (d) { return d.weight_kg; });
  if (goal) vals.push(goal);
  var mn = Math.min.apply(null, vals) - .8, mx = Math.max.apply(null, vals) + .8, n = items.length;
  function y(v) { return H - (v - mn) / (mx - mn) * H; }
  function x(i) { return n > 1 ? i * (W / (n - 1)) : W / 2; }
  var pts = items.map(function (d, i) { return x(i).toFixed(1) + ',' + y(d.weight_kg).toFixed(1); }).join(' ');
  var every = Math.max(1, Math.ceil(n / 7));
  return '<svg class="chart" viewBox="-16 -14 ' + (W + 32) + ' ' + (H + 44) + '" style="width:100%;display:block" role="img" aria-label="' + esc(t('weight_trend')) + '">' +
    [0, .25, .5, .75, 1].map(function (f) { return '<line class="grid-l" x1="0" x2="' + W + '" y1="' + f * H + '" y2="' + f * H + '"/>'; }).join('') +
    (goal ? '<line x1="0" x2="' + W + '" y1="' + y(goal).toFixed(1) + '" y2="' + y(goal).toFixed(1) + '" stroke="var(--good)" stroke-width="1.5" stroke-dasharray="5 5"/><text x="' + W + '" y="' + (y(goal) - 8).toFixed(1) + '" text-anchor="end" style="fill:var(--good)">' + esc(t('goal')) + ' ' + goal + ' ' + esc(t('kg')) + '</text>' : '') +
    '<defs><linearGradient id="gW" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3BE07A" stop-opacity=".35"/><stop offset="1" stop-color="#3BE07A" stop-opacity="0"/></linearGradient></defs>' +
    (n > 1 ? '<polygon points="' + x(0) + ',' + H + ' ' + pts + ' ' + x(n - 1) + ',' + H + '" fill="url(#gW)"/><polyline points="' + pts + '" fill="none" stroke="var(--accent)" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>' : '') +
    items.map(function (d, i) {
      var last = i === n - 1;
      return '<circle cx="' + x(i).toFixed(1) + '" cy="' + y(d.weight_kg).toFixed(1) + '" r="' + (last ? 6 : 3.5) + '" fill="' + (last ? 'var(--accent)' : 'var(--surface)') + '" stroke="var(--accent)" stroke-width="' + (last ? 3 : 2) + '"' + (last ? ' style="filter:drop-shadow(0 0 6px rgba(59,224,122,.6))"' : '') + '><title>' + esc(fmtDate(d.date, { day: 'numeric', month: 'short' })) + ': ' + d.weight_kg + ' kg</title></circle>' +
        (i % every === 0 || last ? '<text x="' + x(i).toFixed(1) + '" y="' + (H + 24) + '" text-anchor="middle">' + esc(fmtDate(d.date, { day: 'numeric', month: 'short' })) + '</text>' : '');
    }).join('') + '</svg>';
}
function vHistory() {
  var h = S.hist, w = S.weights.items, goal = S.weights.goal_weight_kg, d = S.dayView;
  var logged = h.days.filter(function (x) { return x.meals; });
  var sum = logged.reduce(function (a, x) { a.p += x.protein_g * 4; a.c += x.carbs_g * 4; a.f += x.fat_g * 9; return a; }, { p: 0, c: 0, f: 0 });
  var e = sum.p + sum.c + sum.f || 1;
  var wCur = w.length ? w[w.length - 1].weight_kg : null, wStart = w.length ? w[0].weight_kg : null, ch = wCur != null ? wCur - wStart : 0;
  var wProg = wCur != null && goal && wStart !== goal ? clamp((wStart - wCur) / (wStart - goal), 0, 1) : null;
  return '<div class="view">' + sectionHead(t('history'), t('history_title'), t('history_sub')) +
    '<div class="wrap"><div class="grid">' +
    '<div class="card c12 pad-lg"><div class="between wrapx" style="margin-bottom:18px"><div><h3>' + t('calories') + '</h3><div class="legend" style="margin-top:6px"><span><i class="dot" style="background:#10A452"></i>' + t('eaten') + '</span><span><i class="dot" style="background:var(--lime)"></i>' + t('selected_day') + '</span><span><i class="dot" style="background:var(--care)"></i>&gt;110% ' + t('of_target') + '</span></div></div>' +
    segBtns('hist', h.days.length, [[7, t('d7')], [30, t('d30')]]) + '</div>' +
    barChart(h.days, h.target, d.date) +
    '<div class="tiny row" style="gap:6px;margin-top:8px">' + ic('info', 12) + (logged.length ? t('tap_day') : t('no_history')) + '</div></div>' +
    macroWeek(h.days.slice(-7), S.me.targets) +
    '<div class="card c3"><div class="big num">' + (det() ? nf(h.avg_kcal) : '—') + '</div><div class="cap">' + t('avg_intake') + ' (kcal)</div></div>' +
    '<div class="card c3"><div class="big num" style="color:' + bc(h.avg_score) + '">' + (h.avg_score == null ? '—' : h.avg_score) + '</div><div class="cap">' + t('avg_score') + '</div></div>' +
    '<div class="card c3"><div class="big num">' + h.days_logged + '<span class="tiny" style="font-size:16px"> / ' + h.days.length + '</span></div><div class="cap">' + t('days_logged') + '</div></div>' +
    '<div class="card c3"><div class="big num">' + (S.today ? S.today.streak : 0) + '</div><div class="cap">' + t('day_streak') + '</div></div>' +
    dayDetail(d) +
    '<div class="c12 sechead" id="weight"><h2>' + t('body') + '</h2></div>' +
    '<div class="card w c5 pad-lg"><h3>' + t('macros_avg') + '</h3><div class="cap" style="margin-bottom:20px">% ' + t('of_energy') + '</div>' +
    (logged.length ? '<div class="bar" style="height:14px;border-radius:7px;display:flex"><i style="width:' + (sum.p / e * 100) + '%;background:var(--c-protein);border-radius:0"></i><i style="width:' + (sum.c / e * 100) + '%;background:var(--c-carbs);border-radius:0"></i><i style="width:' + (sum.f / e * 100) + '%;background:var(--c-fat);border-radius:0"></i></div>' +
      '<div class="legend" style="margin-top:14px"><span><i class="dot" style="background:var(--c-protein)"></i>' + t('protein') + ' ' + Math.round(sum.p / e * 100) + '%</span><span><i class="dot" style="background:var(--c-carbs)"></i>' + t('carbs') + ' ' + Math.round(sum.c / e * 100) + '%</span><span><i class="dot" style="background:var(--c-fat)"></i>' + t('fat') + ' ' + Math.round(sum.f / e * 100) + '%</span></div>' +
      '<div class="tiny" style="margin-top:14px">' + t('target') + ': ' + t('protein') + ' 25% · ' + t('carbs') + ' 50% · ' + t('fat') + ' 25%</div>' : '<div class="cap">' + t('no_history') + '</div>') + '</div>' +
    '<div class="card c7 pad-lg"><div class="between wrapx" style="margin-bottom:18px"><div><h3>' + t('weight_trend') + '</h3><div class="cap">' + (wCur == null ? t('no_weight') : det() ? f1(wCur) + ' ' + t('kg') + (w.length > 1 ? ' · ' + t('since_start', { d: (ch > 0 ? '+' : '') + f1(ch) }) : '') + (goal ? ' · ' + t('kg_to_goal', { d: f1(Math.abs(wCur - goal)) }) : '') : t('trending', { dir: ch <= 0 ? t('down') : t('up') })) + '</div></div>' +
    '<div class="row" style="gap:8px"><button class="btn sm" data-act="logweight">' + ic('plus', 13) + t('log_weight') + '</button><button class="btn sm ghost" data-act="editgoal">' + t('set_goal_w') + '</button></div></div>' +
    (w.length ? weightChart(w.slice(-30), goal) : emptyState('scale', t('no_weight'))) +
    (wProg != null ? '<div style="margin-top:18px"><div class="bar" style="height:10px;border-radius:5px"><i style="width:' + (wProg * 100) + '%;background:var(--good)"></i></div><div class="between" style="margin-top:8px"><span class="tiny num">' + f1(wStart) + ' ' + t('kg') + '</span><span class="tiny">' + t('to_goal', { p: Math.round(wProg * 100) }) + '</span><span class="tiny num">' + f1(goal) + ' ' + t('kg') + '</span></div></div>' : '') + '</div>' +
    (w.length ? '<div class="card c12"><h3 style="margin-bottom:8px">' + t('recent') + '</h3><div class="list">' + w.slice(-6).reverse().map(function (x, i) {
      var prev = w[w.length - 2 - i], delta = prev ? x.weight_kg - prev.weight_kg : 0;
      return '<div class="trow" style="padding:10px 0"><div class="ic" style="width:32px;height:32px;color:' + (delta <= 0 ? 'var(--good)' : 'var(--care)') + '">' + ic(delta <= 0 ? 'down' : 'up', 14) + '</div>' +
        '<div class="grow"><div class="num" style="font-size:14px">' + f1(x.weight_kg) + ' ' + t('kg') + '</div><div class="tiny">' + esc(fmtDate(x.date, { weekday: 'short', day: 'numeric', month: 'short' })) + '</div></div>' +
        (prev ? '<span class="cap num" style="color:' + (delta <= 0 ? 'var(--good)' : 'var(--care)') + '">' + (delta > 0 ? '+' : '') + f1(delta) + '</span>' : '') +
        '<button class="iconbtn danger" data-act="delweight" data-v="' + x.id + '" aria-label="' + esc(t('remove')) + '">' + ic('x', 14) + '</button></div>';
    }).join('') + '</div></div>' : '') +
    '</div></div></div>';
}


/* ---------- Exercise ---------- */
var ACTS = [['walk', 'walk'], ['run', 'run'], ['cycle', 'bike'], ['swim', 'swim'], ['strength', 'gym'], ['yoga', 'yoga'],
  ['hiit', 'bolt'], ['football', 'ball'], ['badminton', 'ball'], ['muay_thai', 'flame'], ['other', 'heart']];
var ACT_ICON = {}; ACTS.forEach(function (a) { ACT_ICON[a[0]] = a[1]; });
/* Mirror of METS in app/web/exercise.py, for the live estimate in the form. */
var METS = { walk: [2.8, 3.5, 5.0], run: [7.0, 9.8, 11.5], cycle: [4.0, 6.8, 10.0], swim: [5.0, 7.0, 9.8], strength: [3.5, 5.0, 6.0],
  yoga: [2.5, 3.0, 4.0], hiit: [6.0, 8.0, 10.0], football: [5.0, 7.0, 10.0], badminton: [4.5, 5.5, 7.0], muay_thai: [5.3, 7.8, 10.3], other: [3.0, 4.5, 6.0] };
var DISTANCE_ACTS = ['walk', 'run', 'cycle', 'swim'];
function estKcal(f) {
  var w = S.me.profile ? S.me.profile.weight_kg : 65, met = METS[f.type][{ light: 0, moderate: 1, hard: 2 }[f.intensity]];
  return Math.round(met * w * (+f.minutes || 0) / 60);
}
function exRow(a) {
  return '<div class="trow" style="padding:11px 0"><div class="ic" style="width:36px;height:36px;color:var(--good)">' + ic(ACT_ICON[a.activity_type] || 'heart', 16) + '</div>' +
    '<div class="grow"><div class="ellipsis" style="font-size:14px">' + esc(a.name || t('a_' + a.activity_type)) + '</div><div class="tiny ellipsis num">' +
    [esc(a.time), Math.round(a.duration_min) + ' ' + t('min'), a.distance_km ? f1(a.distance_km) + ' km' : '', a.source !== 'manual' ? t('src_' + a.source) : ''].filter(Boolean).join(' · ') + '</div></div>' +
    (det() ? '<span class="pill good num">' + (a.kcal_estimated ? '~' : '') + nf(a.kcal) + ' kcal</span>' : '<span class="pill good">' + t('i_' + a.intensity) + '</span>') +
    '<button class="iconbtn danger" data-act="delex" data-v="' + a.id + '" aria-label="' + esc(t('remove')) + '">' + ic('x', 14) + '</button></div>';
}
function minutesChart(days) {
  var W = 640, H = 170, n = days.length, mx = Math.max(60, Math.max.apply(null, days.map(function (d) { return d.minutes; })) * 1.15);
  var bw = W / n, gap = n > 14 ? 3 : 12, every = n > 14 ? 5 : 1;
  return '<svg class="chart" viewBox="-6 -10 ' + (W + 12) + ' ' + (H + 34) + '" style="width:100%;display:block" role="img" aria-label="' + esc(t('this_week')) + '">' +
    '<defs><linearGradient id="gMin" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#B9A6FF"/><stop offset="1" stop-color="#6D4DF2"/></linearGradient></defs>' +
    days.map(function (d, i) {
      var bwid = Math.min(bw - gap, n > 14 ? 14 : 32), x = i * bw + (bw - bwid) / 2, h = d.minutes ? Math.max(bwid, d.minutes / mx * H) : 0, rx = (bwid / 2).toFixed(1);
      return '<rect class="track" x="' + x.toFixed(1) + '" y="0" width="' + bwid.toFixed(1) + '" height="' + H + '" rx="' + rx + '"/>' +
        '<rect class="bar-r" x="' + x.toFixed(1) + '" y="' + (H - h).toFixed(1) + '" width="' + bwid.toFixed(1) + '" height="' + h.toFixed(1) + '" rx="' + rx + '" fill="url(#gMin)"><title>' +
        esc(fmtDate(d.date, { weekday: 'short', day: 'numeric', month: 'short' })) + ': ' + d.minutes + ' ' + t('min') + ' · ' + nf(d.kcal) + ' kcal</title></rect>' +
        (i % every === 0 || i === n - 1 ? '<text x="' + (x + bwid / 2).toFixed(1) + '" y="' + (H + 20) + '" text-anchor="middle">' + esc(n > 14 ? fmtDate(d.date, { day: 'numeric', month: 'short' }) : fmtDate(d.date, { weekday: 'short' })) + '</text>' : '');
    }).join('') + '</svg>';
}
function vExercise() {
  var x = S.ex, td = x.today, wk = x.days.slice(-7), weekMin = x.week_minutes, weekKcal = wk.reduce(function (a, d) { return a + d.kcal; }, 0);
  var activeDays = wk.filter(function (d) { return d.minutes; }).length, goalPct = clamp(weekMin / 150, 0, 1);
  var CONN = { strava: ['run', '#FC4C02'], apple_health: ['heart', '#FF2D55'], health_connect: ['act', '#1A73E8'] };
  return '<div class="view"><section class="hero wrap"><div class="eyebrow">' + t('exercise') + '</div>' +
    '<div class="display" style="color:var(--good)">' + (det() ? nf(td.kcal) : td.minutes) + '<span style="font-size:.3em;letter-spacing:-.02em;margin-left:8px;color:var(--ink2);font-weight:600">' + (det() ? 'kcal' : t('min')) + '</span></div>' +
    '<div class="sub">' + (det() ? t('ex_sub_det', { e: nf(td.earned) }) : t('ex_sub_simple')) + '</div>' +
    '<div style="margin-top:24px"><button class="btn lg" data-act="logex">' + ic('plus', 16) + t('log_exercise') + '</button></div>' +
    '<div class="strip">' + [[td.minutes, t('min') + ' ' + t('today').toLowerCase()], [weekMin, t('week_min')], [det() ? nf(weekKcal) : '—', t('week_kcal')], [activeDays + '/7', t('active_days')]]
      .map(function (s2) { return '<div><div class="n">' + s2[0] + '</div><div class="l">' + s2[1] + '</div></div>'; }).join('') + '</div></section>' +
    '<div class="wrap"><div class="grid">' +
    '<div class="card c7 pad-lg"><div class="between wrapx" style="margin-bottom:20px"><h3>' + t('this_week') + '</h3>' + segBtns('exdays', S.exDays, [[7, t('d7')], [30, t('d30')]]) + '</div>' +
    (x.days.some(function (d) { return d.minutes; }) ? minutesChart(x.days) : emptyState('run', t('ex_none'))) + '</div>' +
    '<div class="card c5 pad-lg col" style="align-items:center;text-align:center;justify-content:center"><h3>' + t('week_goal') + '</h3>' +
    ring(160, 14, goalPct, ['#6D4DF2', '#B9A6FF'], '<div class="num" style="font-size:34px;font-weight:700;letter-spacing:-.04em">' + weekMin + '</div><div class="tiny">/ 150 ' + t('min') + '</div>', t('week_goal')) +
    '<div class="tiny" style="max-width:280px">' + t('week_goal_sub') + '</div></div>' +
    '<div class="card w c12"><h3 style="margin-bottom:8px">' + t('recent_ex') + '</h3>' +
    (x.recent.length ? '<div class="list">' + x.recent.map(function (a) {
      return exRow(a).replace('<div class="tiny ellipsis num">', '<div class="tiny ellipsis num">' + esc(fmtDate(a.date, { weekday: 'short', day: 'numeric', month: 'short' })) + ' · ');
    }).join('') + '</div>' : emptyState('run', t('ex_none'))) + '</div>' +
    '<div class="c12" style="margin-top:20px"><h2 style="font-size:28px;margin:0">' + t('connections') + '</h2><div class="cap" style="margin-top:4px">' + t('connections_sub') + '</div></div>' +
    x.connections.map(function (c) {
      var m = CONN[c.id];
      return '<div class="card w c4"><div class="between" style="margin-bottom:16px"><div class="row"><div class="ic" style="color:' + m[1] + '">' + ic(m[0]) + '</div><h3>' + t('src_' + c.id) + '</h3></div>' +
        (c.available ? '' : '<span class="pill">' + t('coming_soon') + '</span>') + '</div><div class="cap" style="min-height:40px">' + t('c_' + c.id) + '</div>' +
        '<button class="btn sm ghost" style="margin-top:16px" disabled>' + ic('link', 13) + t('connect') + '</button></div>';
    }).join('') +
    '</div></div></div>';
}
function mExercise() {
  var f = S.exForm, est = estKcal(f), kcal = f.kcal !== '' ? +f.kcal : est;
  return modalHead(t('log_exercise'), '') + '<form id="exform" novalidate>' +
    '<div class="lbl" style="margin-bottom:10px">' + t('activity') + '</div><div class="row wrapx" style="gap:8px;margin-bottom:20px">' +
    ACTS.map(function (a) { return '<button type="button" class="chip" data-act="exset" data-k="type" data-v="' + a[0] + '" aria-pressed="' + (f.type === a[0]) + '">' + ic(a[1], 14) + t('a_' + a[0]) + '</button>'; }).join('') + '</div>' +
    '<div class="formgrid">' +
    '<div class="field"><label for="exmin">' + t('duration') + '</label><div class="input-wrap"><input class="input num" id="exmin" data-ex="minutes" type="number" inputmode="numeric" min="1" max="600" value="' + esc(f.minutes) + '" required><span class="suffix">' + t('min') + '</span></div>' +
    '<div class="row" style="gap:6px;margin-top:4px">' + [15, 30, 45, 60, 90].map(function (m) { return '<button type="button" class="btn sm ghost" style="padding:4px 10px" data-act="exset" data-k="minutes" data-v="' + m + '">' + m + '</button>'; }).join('') + '</div></div>' +
    '<div class="field"><span class="lbl">' + t('intensity') + '</span>' + segBtns('exint', f.intensity, [['light', t('i_light')], ['moderate', t('i_moderate')], ['hard', t('i_hard')]], true) + '</div>' +
    (DISTANCE_ACTS.indexOf(f.type) >= 0 ? '<div class="field"><label for="exdist">' + t('distance') + '</label><div class="input-wrap"><input class="input num" id="exdist" data-ex="distance" type="number" inputmode="decimal" min="0" max="500" step="0.1" value="' + esc(f.distance) + '"><span class="suffix">km</span></div></div>' : '') +
    '<div class="field"><label for="exwhen">' + t('when') + '</label><div class="row" style="gap:8px"><input class="input num" id="exwhen" data-ex="date" type="date" max="' + nowParts().date + '" value="' + esc(f.date) + '"><input class="input num" data-ex="time" type="time" value="' + esc(f.time) + '" aria-label="' + esc(t('when')) + '" style="max-width:120px"></div></div>' +
    '<div class="field span2"><label for="exname">' + t('ex_name') + '</label><input class="input" id="exname" data-ex="name" maxlength="80" placeholder="' + esc(t('ex_name_ph')) + '" value="' + esc(f.name) + '"></div>' +
    '</div>' +
    '<div class="targetbox" style="margin-top:20px"><div class="cap">' + t('est_burn') + '</div><div class="num" id="exest" style="font-size:40px;font-weight:700;letter-spacing:-.04em;color:var(--good)">' + nf(kcal) + ' kcal</div>' +
    '<div class="tiny" id="exearn">+' + nf(kcal * 0.5) + ' kcal ' + t('to_budget') + ' · ' + t('est_note') + '</div></div>' +
    '<div class="field" style="margin-top:16px"><label for="exkcal">' + t('from_device') + '</label><div class="input-wrap"><input class="input num" id="exkcal" data-ex="kcal" type="number" inputmode="numeric" min="0" max="5000" placeholder="' + est + '" value="' + esc(f.kcal) + '"><span class="suffix">kcal</span></div></div>' +
    '<div class="hr"></div><div class="row" style="gap:10px"><button class="btn" type="submit"' + (S.busy ? ' disabled' : '') + '>' + (S.busy ? '<span class="spin"></span>' : ic('check', 14)) + t('save_ex') + '</button><button class="btn ghost" type="button" data-act="closemodal">' + t('cancel') + '</button></div></form>';
}
function updateExEstimate() {
  var f = S.exForm, est = estKcal(f), kcal = f.kcal !== '' ? +f.kcal : est;
  var e = document.getElementById('exest'); if (e) e.textContent = nf(kcal) + ' kcal';
  var r = document.getElementById('exearn'); if (r) r.textContent = '+' + nf(kcal * 0.5) + ' kcal ' + t('to_budget') + ' · ' + t('est_note');
  var k = document.getElementById('exkcal'); if (k) k.placeholder = est;
}
function newExForm() {
  var now = nowParts();
  return { type: 'walk', minutes: 30, intensity: 'moderate', distance: '', kcal: '', name: '', date: now.date, time: now.hm };
}
function refreshAfterExercise() {
  S.hist = null;
  return Promise.all([loadDay(), S.view === 'exercise' ? loadExercise() : null, S.diaryDate ? loadDay(S.diaryDate) : null, S.view === 'history' ? loadHist() : null]).then(function () { render(); });
}


/* ---------- Plan ---------- */
var ST_PILL = { on_target: 'good', over: 'mod', under: 'blue', below_floor: 'care', empty: '' };
function pItem(it, isToday) {
  return '<div class="pitem' + (it.logged ? ' done' : '') + '"><span class="dot" style="width:7px;height:7px;background:' + bc(it.score) + '"></span>' +
    '<span class="nm" title="' + esc(dishName(it)) + '">' + esc(dishName(it)) + '</span>' + (det() ? '<span class="tiny num">' + nf(it.kcal) + '</span>' : '') +
    (isToday && !it.logged ? '<button class="iconbtn" data-act="plog" data-v="' + it.id + '" aria-label="' + esc(t('log_planned') + ' ' + dishName(it)) + '" title="' + esc(t('log_planned')) + '">' + ic('check', 13) + '</button>' : '') +
    (it.logged ? '' : '<button class="iconbtn danger" data-act="pdel" data-v="' + it.id + '" aria-label="' + esc(t('remove') + ' ' + dishName(it)) + '">' + ic('x', 12) + '</button>') + '</div>';
}
function vPlan() {
  var P = S.plan, sm = P.summary, today = S.today ? S.today.date : P.start;
  var first = P.days[0].date, last = P.days[P.days.length - 1].date;
  var range = fmtDate(first, { day: 'numeric', month: 'short' }) + ' – ' + fmtDate(last, { day: 'numeric', month: 'short' });
  var deficit = sm.total_deficit, kg = sm.projected_kg;
  var stats = [
    [sm.avg_kcal == null ? '—' : det() ? nf(sm.avg_kcal) : bl(null), t('planned_avg')],
    [det() ? nf(sm.avg_target) : '—', t('avg_target')],
    [sm.planned_days ? (det() ? nf(Math.abs(deficit)) : '—') : '—', deficit >= 0 ? t('week_deficit') : t('week_surplus'), sm.planned_days ? (deficit >= 0 ? 'var(--good)' : 'var(--mod)') : ''],
    [sm.planned_days ? (kg > 0 ? '+' : kg < 0 ? '−' : '') + f1(Math.abs(kg)) + ' ' + t('kg') : '—', t('projected')]
  ];
  return '<div class="view"><section class="hero wrap"><div class="eyebrow">' + t('plan') + '</div><h1>' + t('plan_title') + '</h1><div class="sub">' + t('plan_sub') + '</div>' +
    '<div class="row wrapx" style="gap:8px;margin-top:20px">' +
    '<button class="iconbtn" data-act="pweek" data-v="-7" aria-label="' + esc(t('prev_week')) + '"' + (first <= today ? ' disabled style="opacity:.3"' : '') + '>' + ic('chevl', 18) + '</button>' +
    '<span class="pill num" style="font-size:13px;padding:7px 14px">' + esc(range) + '</span>' +
    '<button class="iconbtn" data-act="pweek" data-v="7" aria-label="' + esc(t('next_week')) + '">' + ic('chev', 18) + '</button></div>' +
    '<div style="margin-top:16px"><button class="btn" data-act="pgen">' + (S.busy ? '<span class="spin"></span>' : ic('bolt', 15)) + t('auto_plan') + '</button></div>' +
    '<div class="strip">' + stats.map(function (x) { return '<div><div class="n"' + (x[2] ? ' style="color:' + x[2] + '"' : '') + '>' + x[0] + '</div><div class="l">' + x[1] + '</div></div>'; }).join('') + '</div></section>' +
    '<div class="wrap">' + (sm.planned_days ? '' : '<div class="card w" style="margin-top:20px">' + emptyState('calendar', t('plan_empty_cta')) + '</div>') +
    '<div class="planweek">' + P.days.map(function (d) {
      var pct = d.target ? clamp(d.kcal / d.target, 0, 1.25) : 0, barCol = d.status === 'over' ? 'var(--mod)' : d.status === 'below_floor' ? 'var(--care)' : 'var(--good)';
      var slots = ['breakfast', 'lunch', 'dinner', 'snack'].map(function (sl) {
        var its = d.items.filter(function (i) { return i.slot === sl; });
        return its.length ? '<div class="slotl">' + t(sl) + '</div>' + its.map(function (i) { return pItem(i, d.is_today); }).join('') : '';
      }).join('');
      return '<div class="pday' + (d.is_today ? ' today' : '') + '"><div class="between"><div><div style="font-weight:600;font-size:14px">' + esc(fmtDate(d.date, { weekday: 'short' })) + '</div>' +
        '<div class="tiny">' + esc(fmtDate(d.date, { day: 'numeric', month: 'short' })) + (d.is_today ? ' · ' + t('today') : '') + '</div></div>' +
        (d.items.length ? '<span class="pill ' + ST_PILL[d.status] + '" style="font-size:11px;padding:3px 8px">' + t('st_' + d.status) + '</span>' : '') + '</div>' +
        '<div><div class="bar"><i style="width:' + Math.min(100, pct * 100) + '%;background:' + barCol + '"></i></div>' +
        (det() ? '<div class="between tiny num" style="margin-top:5px"><span>' + nf(d.kcal) + ' / ' + nf(d.target) + (d.target_custom ? ' *' : '') + '</span>' +
          (d.deficit != null ? '<span style="color:' + (d.deficit >= 0 ? 'var(--good)' : 'var(--mod)') + '">' + (d.deficit >= 0 ? '−' : '+') + nf(Math.abs(d.deficit)) + '</span>' : '') + '</div>' : '') + '</div>' +
        (d.items.length ? '<div>' + slots + '</div>' : '<div class="tiny" style="padding:8px 0">' + t('nothing_planned') + '</div>') +
        (d.status === 'below_floor' ? '<div class="tiny" style="color:var(--care)">' + t('plan_floor_warn', { n: nf(P.floor) }) + '</div>' : '') +
        '<div class="pfoot"><button class="link" style="font-size:13px" data-act="padd" data-v="' + d.date + '">' + ic('plus', 14) + t('add_to_plan') + '</button>' +
        '<div class="row" style="gap:12px"><button class="link" style="font-size:12px;color:var(--ink2)" data-act="pshuffle" data-v="' + d.date + '">' + ic('shuffle', 12) + t('reshuffle') + '</button>' +
        '<button class="link" style="font-size:12px;color:var(--ink2)" data-act="ptarget" data-v="' + d.date + '">' + ic('target', 12) + t('edit_target') + '</button></div></div></div>';
    }).join('') + '</div>' +
    '<div class="grid"><div class="card w c12 row" style="align-items:flex-start"><div class="ic" style="color:var(--blue)">' + ic('info') + '</div><div class="cap">' +
    t('projected_note') + ' ' + t('target_range', { a: nf(P.min_target), b: nf(P.max_target) }) + ' ' + t('maintenance') + ': ' + nf(P.maintenance) + ' kcal.</div></div></div>' +
    '</div></div>';
}
function mPlanAdd() {
  var a = S.pAdd, list = a.results || S.scan.popular || [];
  var head = modalHead(t('add_to_plan'), esc(fmtDate(a.date)));
  var body = '<div class="lbl" style="margin-bottom:8px">' + t('log_as') + '</div>' + segBtns('pslot', a.slot, ['breakfast', 'lunch', 'dinner', 'snack'].map(function (x) { return [x, t(x)]; }), true);
  if (a.pick) {
    var per = a.pick.per_100g, f = a.grams / 100;
    body += '<div class="card" style="margin-top:18px;padding:18px"><div class="between"><div class="grow"><div style="font-weight:500" class="ellipsis">' + esc(dishName(a.pick)) + '</div><div class="tiny">' + esc(dishAlt(a.pick)) + '</div></div>' +
      '<button class="iconbtn" data-act="punpick" aria-label="' + esc(t('close')) + '">' + ic('x', 14) + '</button></div>' +
      '<div class="lbl" style="margin:16px 0 8px">' + t('how_much') + '</div><div class="row" style="gap:14px"><input class="sl" type="range" min="50" max="600" step="10" value="' + a.grams + '" data-pg="1" aria-label="' + esc(t('how_much')) + '"><span class="cap num" id="pgv" style="width:56px;text-align:right">' + a.grams + ' g</span></div>' +
      '<div class="between" style="margin-top:14px"><span class="cap">' + t('total') + '</span><span class="num" id="pgk" style="font-size:24px;font-weight:700">' + nf(per.kcal * f) + ' kcal</span></div></div>' +
      '<div class="hr"></div><div class="row" style="gap:10px"><button class="btn" data-act="padddo">' + ic('plus', 14) + t('add_to_plan') + '</button><button class="btn ghost" data-act="closemodal">' + t('cancel') + '</button></div>';
  } else {
    body += '<div class="input-wrap" style="margin:18px 0 6px"><span class="prefix">' + ic('search', 16) + '</span><input class="input has-prefix" id="planq" type="search" autocomplete="off" placeholder="' + esc(t('search_ph')) + '" value="' + esc(a.q || '') + '" aria-label="' + esc(t('pick_dish')) + '" autofocus></div>' +
      '<div id="planres" class="list">' + planList(list) + '</div>';
  }
  return head + body;
}
function planList(list) {
  if (!list.length) return '<div class="cap" style="padding:14px 0">' + t('no_results') + '</div>';
  return list.map(function (d, i) {
    return '<button class="trow pickrow" style="border-radius:12px;padding:9px 8px" data-act="ppick" data-i="' + i + '">' + thumb(null, 32) +
      '<div class="grow"><div class="ellipsis" style="font-size:14px">' + esc(dishName(d)) + '</div><div class="tiny ellipsis">' + esc(dishAlt(d)) + (det() ? ' · ' + nf(d.per_100g.kcal) + ' kcal ' + t('per100') : '') + '</div></div>' + ic('chev', 15) + '</button>';
  }).join('');
}
function mPlanTarget() {
  var p = S.pTarget, P = S.plan, def = P.default_target, defi = P.maintenance - p.value;
  return modalHead(t('day_target'), esc(fmtDate(p.date))) +
    '<div style="text-align:center;padding:6px 0 14px"><div class="num" id="ptv" style="font-size:56px;font-weight:700;letter-spacing:-.05em">' + nf(p.value) + '</div><div class="cap">kcal</div>' +
    '<div class="cap num" id="ptd" style="margin-top:8px;color:' + (defi >= 0 ? 'var(--good)' : 'var(--mod)') + '">' + (defi >= 0 ? t('deficit_day', { n: nf(defi) }) : t('surplus_day', { n: nf(-defi) })) + ' ' + t('vs_maint') + '</div></div>' +
    '<input class="sl" type="range" min="' + P.min_target + '" max="' + P.max_target + '" step="10" value="' + p.value + '" data-pt="1" aria-label="' + esc(t('day_target')) + '">' +
    '<div class="between" style="margin-top:8px"><span class="tiny num">' + nf(P.min_target) + '</span><span class="tiny num">' + nf(P.max_target) + '</span></div>' +
    '<div class="tiny" style="margin-top:12px">' + t('target_range', { a: nf(P.min_target), b: nf(P.max_target) }) + '</div>' +
    '<div class="hr"></div><div class="row wrapx" style="gap:10px"><button class="btn" data-act="ptsave">' + t('save') + '</button>' +
    (p.custom ? '<button class="btn ghost" data-act="ptreset">' + t('reset_default') + ' (' + nf(def) + ')</button>' : '') +
    '<button class="btn ghost" data-act="closemodal">' + t('cancel') + '</button></div>';
}
function reloadPlan(msg) {
  return Promise.all([loadPlan(), loadDay()]).then(function () { if (msg) toast(msg); render(); });
}

/* ---------- Buddy (XP, looks, badges) ---------- */
var BADGE_EMOJI = { first_meal: '\ud83c\udf5a', streak_3: '\ud83d\udd25', streak_7: '\u26a1', streak_30: '\ud83c\udfc6', explorer_10: '\ud83e\udded', balanced_10: '\u2696\ufe0f', mover_5: '\ud83c\udfc3', early_bird_5: '\ud83c\udf05', circle: '\ud83e\udd1d', cheerleader_5: '\ud83d\udce3', level_5: '\u2b50' };
function vBuddy() {
  var g = S.game, d = S.today, mood = d && d.buddy ? d.buddy.mood : 'happy';
  var pct = Math.round((g.xp - g.level_xp) / Math.max(1, g.next_xp - g.level_xp) * 100);
  return '<div class="view">' + sectionHead(t('buddy_page'), t('buddy_title'), t('buddy_sub')) + '<div class="wrap"><div class="grid">' +
    '<div class="card c12 hero-card between wrapx" style="gap:24px"><div class="row" style="gap:18px">' + buddySvg(mood, 160, { style: g.style, streak: g.streak, active: d && d.exercise.minutes >= 20 }) +
    '<div><div class="hc-tag">' + t('lv', { n: g.level }) + '</div><div class="num" style="font-size:44px;font-weight:700;letter-spacing:-.04em;margin-top:6px">' + nf(g.xp) + ' <span style="font-size:16px;color:var(--hero-ink2)">XP</span></div>' +
    '<div class="xpbar" style="margin-top:10px;min-width:220px"><span class="bar grow"><i style="width:' + pct + '%;background:var(--lime)"></i></span><span class="tiny num" style="color:var(--hero-ink2)">' + t('xp_to_next', { a: nf(g.xp), b: nf(g.next_xp) }) + '</span></div></div></div>' +
    '<div class="tiny" style="max-width:360px;color:var(--hero-ink2)">' + t('xp_how') + '</div></div>' +
    '<div class="c12 sechead"><h2>' + t('styles') + '</h2></div>' +
    g.styles.map(function (s) {
      var on = g.style === s.id, need = s.needs ? (s.needs.level ? t('need_level', { n: s.needs.level }) : s.needs.badge ? t('need_badge', { b: t('b_' + s.needs.badge) }) : t('need_premium')) : '';
      return '<div class="card c4 lookcard' + (on ? ' on' : '') + (s.unlocked ? '' : ' off') + '">' + buddySvg('happy', 96, { style: s.id }) +
        '<div class="grow"><div style="font-weight:650">' + t('s_' + s.id) + (s.needs && s.needs.premium ? ' <span class="pill" style="font-size:10.5px">' + ic('crown', 11) + t('premium') + '</span>' : '') + '</div>' +
        (on ? '<span class="pill good" style="margin-top:8px">' + ic('check', 12) + t('equipped') + '</span>' : s.unlocked ? '<button class="btn sm" style="margin-top:8px" data-act="style" data-v="' + s.id + '">' + t('wear') + '</button>' :
          (s.needs && s.needs.premium ? '<a class="btn sm ghost" style="margin-top:8px" href="#/premium">' + ic('lock', 12) + t('go_premium') + '</a>' : '<div class="tiny" style="margin-top:8px">' + ic('lock', 12) + ' ' + need + '</div>')) + '</div></div>';
    }).join('') +
    '<div class="c12 sechead"><h2>' + t('badges') + '</h2></div>' +
    g.badges.map(function (b) {
      return '<div class="card c3 badge' + (b.earned ? ' earned' : '') + '"><div class="bemoji">' + BADGE_EMOJI[b.id] + '</div><div style="font-weight:650;margin-top:8px">' + t('b_' + b.id) + '</div>' +
        '<div class="bar" style="margin-top:10px"><i style="width:' + Math.round(b.progress / b.goal * 100) + '%;background:' + (b.earned ? 'var(--grad)' : 'var(--ink3)') + '"></i></div><div class="tiny num" style="margin-top:6px">' + t('badge_progress', { a: b.progress, b: b.goal }) + '</div></div>';
    }).join('') + '</div></div></div>';
}

/* ---------- Premium paywall ---------- */
function vPremium() {
  var P = S.premium || { price_thb: 99 }, on = S.me.prefs.premium;
  var feats = [['search', 'search', 'sky'], ['bolt', 'micros', 'violet'], ['target', 'nudges', 'mint'], ['chart', 'report', 'mint'], ['star', 'looks', 'peach']];
  return '<div class="view">' + sectionHead(t('premium'), t('premium_title'), t('premium_sub')) + '<div class="wrap"><div class="grid">' +
    feats.map(function (f) { return '<div class="card c6 row" style="align-items:flex-start"><div class="ic tint-' + f[2] + '">' + ic(f[0]) + '</div><div><h3>' + t('pf_' + f[1]) + '</h3><div class="cap" style="margin-top:4px">' + t('pf_' + f[1] + '_sub') + '</div></div></div>'; }).join('') +
    '<div class="card c12 hero-card between wrapx" style="gap:20px"><div class="row" style="gap:16px">' + buddySvg('happy', 90, { style: 'gold' }) +
    (on ? '<div><div class="hc-tag">' + ic('crown', 13) + ' ' + t('premium_active') + '</div><div style="margin-top:8px;color:var(--hero-ink2)">' + (P.since ? t('premium_since', { d: esc(fmtDate(P.since.slice(0, 10))) }) : '') + '</div></div>'
      : '<div><div class="num" style="font-size:44px;font-weight:700;letter-spacing:-.04em">\u0e3f' + P.price_thb + ' <span style="font-size:16px;color:var(--hero-ink2);font-weight:500">' + t('per_month') + '</span></div><div class="tiny" style="color:var(--hero-ink2);margin-top:4px">' + t('demo_note') + '</div></div>') + '</div>' +
    (on ? '<div class="row wrapx" style="gap:10px"><a class="btn" href="#/report">' + ic('chart', 15) + t('open_report') + '</a><button class="btn ghost" data-act="premium-cancel">' + t('cancel_premium') + '</button></div>'
      : '<button class="btn lg" data-act="premium-on">' + ic('crown', 16) + t('start_premium') + '</button>') + '</div>' +
    '</div></div></div>';
}

/* ---------- Deep report ---------- */
function vReport() {
  var R = S.report, M = S.micros, tg = R.targets, logged = R.days_logged;
  var head = '<section class="hero wrap"><div class="between wrapx" style="gap:16px;align-items:flex-end"><div><div class="eyebrow">' + t('report') + ' \u00b7 ' + esc(fmtDate(R.start, { day: 'numeric', month: 'short' })) + ' \u2013 ' + esc(fmtDate(R.end, { day: 'numeric', month: 'short' })) + '</div><h1>' + t('report_title') + '</h1><div class="sub">' + t('report_sub') + '</div></div>' +
    '<div class="row noprint" style="gap:8px">' + segBtns('repdays', S.repDays || 7, [[7, t('d7')], [30, t('d30')]]) + '<button class="btn sm ghost" data-act="print">' + ic('printer', 13) + t('print') + '</button></div></div></section>';
  if (!logged) return '<div class="view">' + head + '<div class="wrap"><div class="card">' + emptyState('chart', t('no_data')) + '</div></div></div>';
  var kpis = [[nf(R.avg.kcal), t('avg_kcal'), t('vs_target', { n: nf(tg.kcal) })], [R.avg_score == null ? '\u2014' : R.avg_score, t('avg_score'), bl(R.avg_score)],
    [logged + '<span class="tiny" style="font-size:16px"> / ' + R.days.length + '</span>', t('days_logged'), ''], [R.avg.protein_g + ' g', t('avg_protein'), t('vs_target', { n: tg.protein_g + ' g' })]];
  var maxW = Math.max.apply(null, R.weekday.map(function (w) { return w.kcal || 0; }).concat([1]));
  var micros = !M ? '<button class="btn" data-act="micros">' + ic('bolt', 14) + t('micros_btn') + '</button>' : M === 'loading' ? '<button class="btn" disabled><span class="spin"></span>' + t('micros_btn') + '</button><div class="shim" style="height:120px;margin-top:16px"></div>' :
    '<div class="micros">' + M.nutrients.map(function (n) {
      var w = n.pct == null ? 0 : Math.min(100, n.pct), col = n.status === 'high' || n.status === 'low' ? (n.status === 'high' ? 'var(--care)' : 'var(--mod)') : 'var(--good)';
      return '<div class="mrow"><div class="between"><span style="font-weight:600">' + t('n_' + n.id) + '</span><span class="num">' + (n.value == null ? '\u2014' : nf(n.value) + ' ' + n.unit) + ' <span class="tiny">' + t(n.kind === 'limit' ? 'limit_of' : 'target_of', { r: nf(n.ref) + ' ' + n.unit }) + '</span>' +
        (n.status ? ' <span class="pill ' + (n.status === 'ok' ? 'good' : n.status === 'high' ? 'care' : 'mod') + '" style="font-size:11px">' + t('st_' + n.status) + '</span>' : '') + '</span></div>' +
        '<div class="bar" style="margin-top:6px"><i style="width:' + w + '%;background:' + col + '"></i></div>' + (n.sources.length ? '<div class="tiny" style="margin-top:4px">' + esc(t('from_src', { s: n.sources.join(', ') })) + '</div>' : '') + '</div>';
    }).join('') + '</div>' + (M.note ? '<div class="nudge" style="margin-top:14px">' + esc(M.note) + '</div>' : '');
  return '<div class="view report">' + head + '<div class="wrap"><div class="grid">' +
    kpis.map(function (k) { return '<div class="card c3"><div class="big num">' + k[0] + '</div><div class="cap">' + k[1] + '</div>' + (k[2] ? '<div class="tiny" style="margin-top:4px">' + k[2] + '</div>' : '') + '</div>'; }).join('') +
    (R.findings.length ? '<div class="card c12"><h3 style="margin-bottom:12px">' + t('findings') + '</h3><div class="col" style="gap:8px">' + R.findings.map(function (f) { return '<div class="nudge">' + esc(t('f_' + f.key, f)) + '</div>'; }).join('') + '</div></div>' : '') +
    '<div class="card c8 pad-lg"><h3 style="margin-bottom:16px">' + t('daily_kcal') + '</h3>' + barChart(R.days, tg.kcal, null) + '</div>' +
    '<div class="card c4 pad-lg"><h3 style="margin-bottom:16px">' + t('macro_split') + '</h3><div class="bar" style="height:14px;border-radius:7px;display:flex"><i style="width:' + R.split.protein + '%;background:var(--c-protein);border-radius:0"></i><i style="width:' + R.split.carbs + '%;background:var(--c-carbs);border-radius:0"></i><i style="width:' + R.split.fat + '%;background:var(--c-fat);border-radius:0"></i></div>' +
    '<div class="legend" style="margin-top:12px"><span><i class="dot" style="background:var(--c-protein)"></i>' + t('protein') + ' ' + R.split.protein + '%</span><span><i class="dot" style="background:var(--c-carbs)"></i>' + t('carbs') + ' ' + R.split.carbs + '%</span><span><i class="dot" style="background:var(--c-fat)"></i>' + t('fat') + ' ' + R.split.fat + '%</span></div>' +
    '<h3 style="margin:22px 0 12px">' + t('by_weekday') + '</h3><div class="wkbars">' + R.weekday.map(function (w) { return '<div><span style="height:' + (w.kcal ? Math.max(6, w.kcal / maxW * 100) : 0) + '%"></span><small>' + w.weekday.charAt(0) + '</small></div>'; }).join('') + '</div></div>' +
    '<div class="card c4"><h3 style="margin-bottom:8px">' + t('top_dishes') + '</h3><div class="list">' + R.top_dishes.map(function (x) { return '<div class="trow" style="padding:9px 0"><span class="grow ellipsis">' + esc(x.name) + '</span><span class="pill num">' + x.count + '\u00d7</span></div>'; }).join('') + '</div></div>' +
    [['best_meals', R.best_meals], ['toughest_meals', R.toughest_meals]].map(function (b) {
      return '<div class="card c4"><h3 style="margin-bottom:8px">' + t(b[0]) + '</h3><div class="list">' + b[1].map(function (x) { return '<div class="trow" style="padding:9px 0"><span class="grow ellipsis">' + esc(x.name) + '<span class="tiny" style="display:block">' + esc(fmtDate(x.date, { weekday: 'short', day: 'numeric', month: 'short' })) + '</span></span>' + scorePill(x.score) + '</div>'; }).join('') + '</div></div>';
    }).join('') +
    '<div class="card c12 pad-lg"><div class="row" style="margin-bottom:16px"><div class="ic tint-violet">' + ic('bolt') + '</div><div><h3>' + t('micros') + '</h3><div class="tiny">' + t('micros_sub') + '</div></div></div>' + micros + '</div>' +
    '</div></div></div>';
}

/* ---------- Circle ---------- */
function vCircle() {
  var C = S.circle, c = C && C.circle;
  var head = sectionHead(t('circle'), c ? esc(c.name) : t('circle_title'), t('circle_sub'));
  if (!c) {
    return '<div class="view">' + head + '<div class="wrap"><div class="grid">' +
      '<form class="card c6 pad-lg" id="circleform"><div class="row" style="margin-bottom:16px"><div class="ic tint-mint">' + ic('users') + '</div><div><h3>' + t('circle_create') + '</h3><div class="tiny">' + t('circle_create_sub') + '</div></div></div>' +
      '<div class="field"><label for="cname">' + t('circle_name') + '</label><input class="input" id="cname" maxlength="40" required placeholder="' + esc(t('circle_name_ph')) + '"></div>' +
      '<button class="btn" type="submit" style="margin-top:16px">' + ic('plus', 14) + t('create') + '</button></form>' +
      '<form class="card c6 pad-lg" id="joinform"><div class="row" style="margin-bottom:16px"><div class="ic tint-violet">' + ic('link') + '</div><div><h3>' + t('circle_join') + '</h3><div class="tiny">' + t('circle_join_sub') + '</div></div></div>' +
      '<div class="field"><label for="ccode">' + t('invite_code') + '</label><input class="input num" id="ccode" maxlength="12" required autocomplete="off" placeholder="ABC234" style="text-transform:uppercase;letter-spacing:.2em;font-weight:600"></div>' +
      '<button class="btn" type="submit" style="margin-top:16px">' + t('join') + '</button></form>' +
      '</div></div></div>';
  }
  var ms = C.members, opts = C.cheer_options || [];
  return '<div class="view">' + head + '<div class="wrap"><div class="grid">' +
    '<div class="card c12 between wrapx hero-card" style="padding:22px 26px"><div><div class="hc-tag">' + t('invite_title') + '</div><div class="tiny" style="margin-top:6px;color:var(--hero-ink2);max-width:440px">' + t('invite_sub') + '</div></div>' +
    '<div class="row" style="gap:12px"><span class="code num">' + esc(c.code) + '</span><button class="btn sm" data-act="copycode">' + ic('copy', 13) + t('copy') + '</button></div></div>' +
    platesGallery(ms) +
    '<div class="c12 sechead" style="margin-top:8px"><h2>' + t('streak_board') + '</h2></div>' +
    ms.map(function (m, i) {
      var meals = m.meals === null ? '<span class="tiny">' + t('meals_hidden') + '</span>' : m.meals.length ? m.meals.map(function (x) {
        return x.photo_url ? '<button class="pthumb" data-act="photo" data-v="' + esc(x.photo_url) + '" data-credit="' + esc(x.photo_credit || '') + '" data-cap="' + esc(t('photo_meal', { name: m.name, dish: dishName(x) })) + '" style="width:46px;height:46px" title="' + esc(dishName(x)) + '"><img src="' + esc(x.photo_url) + '" alt="' + esc(dishName(x)) + '" loading="lazy"></button>'
          : '<span class="pill" style="font-size:11.5px">' + esc(dishName(x)) + '</span>';
      }).join('') : '<span class="tiny">' + t('no_meals_yet') + '</span>';
      return '<div class="card c4 member' + (m.is_me ? ' me' : '') + '"><div class="row" style="gap:12px;align-items:center"><div class="rank num">' + (i + 1) + '</div>' + buddySvg(m.mood, 74, { active: m.active_min >= 20, streak: m.streak, style: m.style }) +
        '<div class="grow" style="min-width:0"><div class="ellipsis" style="font-weight:650;font-size:16px">' + esc(m.name) + (m.is_me ? ' <span class="tiny">(' + t('you') + ')</span>' : '') + '</div>' +
        '<div class="row wrapx" style="gap:6px;margin-top:6px">' + '<span class="pill blue num">' + t('lv', { n: m.level }) + '</span><span class="streak" style="padding:3px 9px">' + ic('flame', 12) + '<span class="num">' + m.streak + '</span></span>' +
        (m.score != null ? '<span class="pill ' + bk(m.score) + ' num">' + m.score + '</span>' : '') + '<span class="pill">' + t('m_' + m.mood) + '</span></div></div></div>' +
        '<div class="row wrapx" style="gap:5px;margin-top:14px">' + meals + '</div>' +
        (m.active_min ? '<div class="tiny" style="margin-top:8px">' + ic('run', 12) + ' ' + t('active_min', { n: m.active_min }) + '</div>' : '') +
        (m.cheers.length ? '<div class="row wrapx" style="gap:6px;margin-top:10px">' + m.cheers.map(function (x) { return '<span class="pill" title="' + esc(x.from) + '">' + x.emoji + ' ' + esc(x.from) + '</span>'; }).join('') + '</div>' : '') +
        (m.is_me ? '' : '<div class="row" style="gap:6px;margin-top:14px">' + opts.map(function (e) {
          return '<button class="cheer" data-act="cheer" data-member="' + m.id + '" data-v="' + e + '" aria-pressed="' + (m.cheered_by_me === e) + '" aria-label="' + esc(t('cheer') + ' ' + m.name + ' ' + e) + '">' + e + '</button>';
        }).join('') + '</div>') + '</div>';
    }).join('') +
    '<div class="card w c12 between wrapx"><div class="row" style="gap:14px"><button class="sw" role="switch" data-act="circle-share" aria-checked="' + c.share_meals + '" aria-label="' + esc(t('share_meals')) + '"></button><div><div style="font-weight:600">' + t('share_meals') + '</div><div class="tiny">' + t('share_meals_sub') + '</div></div></div>' +
    '<button class="btn sm danger" data-act="circle-leave">' + t('leave_circle') + '</button></div>' +
    '</div></div></div>';
}
function platesGallery(ms) {
  var shots = [];
  ms.forEach(function (m) { (m.meals || []).forEach(function (x) { if (x.photo_url) shots.push({ m: m, x: x }); }); });
  return '<div class="card c12"><div class="between wrapx" style="margin-bottom:14px"><div><h3>' + t('plates_title') + '</h3><div class="tiny">' + t('plates_sub') + '</div></div></div>' +
    (shots.length ? '<div class="plates">' + shots.map(function (p) {
      var cap = t('photo_meal', { name: p.m.name, dish: dishName(p.x) });
      return '<button class="plate" data-act="photo" data-v="' + esc(p.x.photo_url) + '" data-credit="' + esc(p.x.photo_credit || '') + '" data-cap="' + esc(cap) + '"><img src="' + esc(p.x.photo_url) + '" alt="' + esc(cap) + '" loading="lazy">' +
        '<span class="plate-cap"><b>' + esc(p.m.name) + '</b> ' + esc(dishName(p.x)) + (p.x.time ? ' \u00b7 ' + esc(p.x.time) : '') + '</span></button>';
    }).join('') + '</div>' : '<div class="cap">' + t('no_photos') + '</div>') + '</div>';
}
function circleErr(e) {
  var d = e && e.detail;
  toast(d === 'code_not_found' ? t('code_not_found') : d === 'already_in_circle' ? t('already_in') : d === 'circle_full' ? t('circle_full') : errMsg(e), true);
}

/* ---------- Settings ---------- */
function vSettings() {
  var me = S.me, p = me.profile, pr = me.prefs, tg = me.targets;
  var conds = ['vegetarian', 'halal', 'no_pork', 'high_protein', 'low_sugar', 'low_sodium', 'diabetes_friendly', 'kidney_friendly'];
  return '<div class="view">' + sectionHead(t('settings'), esc(pr.display_name || 'Gindee'), '') +
    '<div class="wrap"><div class="grid">' +
    '<div class="card c12 pad-lg between wrapx"><div><h3>' + t('account') + '</h3><div class="cap">' + esc(S.account && S.account.username || (me.line_connected ? 'LINE' : 'Gindee')) + '</div></div>' +
    '<button class="btn sm ghost" data-act="auth-signout">' + t('auth_signout') + '</button></div>' +
    (S.account && S.account.username ? '<form id="passwordform" class="card c12 pad-lg"><div class="row" style="margin-bottom:18px"><div class="ic">' + ic('shield') + '</div><h3>' + t('password_change') + '</h3></div>' +
      '<div class="formgrid"><div class="field"><label for="current-password">' + t('password_current') + '</label><input class="input" id="current-password" type="password" autocomplete="current-password" minlength="10" maxlength="128" required></div>' +
      '<div class="field"><label for="new-password">' + t('password_new') + '</label><input class="input" id="new-password" type="password" autocomplete="new-password" minlength="10" maxlength="128" required></div>' +
      '<div class="field"><label for="confirm-password">' + t('password_confirm') + '</label><input class="input" id="confirm-password" type="password" autocomplete="new-password" minlength="10" maxlength="128" required></div></div>' +
      '<button class="btn sm" type="submit" style="margin-top:14px">' + t('save') + '</button></form>' : '') +
    '<div class="card c12 pad-lg between wrapx"><div class="row"><span class="ic">' + ic('link') + '</span><div><h3>LINE</h3>' +
    (me.line_connected
      ? '<div class="cap">' + ic('check', 14) + ' ' + t('line_connected') + '</div></div></div>' +
        '<button class="btn sm ghost" data-act="line-signout">' + t('line_signout') + '</button>'
      : '<p class="cap">' + t('line_connect_hint') + '</p></div></div>') + '</div>' +
    '<div class="card c12 pad-lg"><div class="between wrapx"><div class="row">' + avatar(pr.display_name, 54, true) +
    '<div><h3 style="font-size:20px">' + esc(pr.display_name || t('profile')) + (pr.nationality ? ' <span title="' + esc(countryName(pr.nationality)) + '">' + flag(pr.nationality) + '</span>' : '') + '</h3><div class="cap">' + (pr.nationality ? esc(countryName(pr.nationality)) + ' \u00b7 ' : '') + t('age_label') + ' ' + p.age + ' \u00b7 ' + Math.round(p.height_cm) + ' ' + t('cm') + ' \u00b7 ' + f1(p.weight_kg) + ' ' + t('kg') + ' \u00b7 ' + t(pr.goal) + '</div></div></div>' +
    '<a class="btn sm ghost" href="#/profile">' + ic('edit', 13) + t('edit_profile') + '</a></div></div>' +

    '<div class="card c6 pad-lg"><div class="row" style="margin-bottom:18px"><div class="ic">' + ic('gear') + '</div><div><h3>' + t('display') + '</h3><div class="tiny">' + t('display_sub') + '</div></div></div>' +
    segBtns('mode', pr.display_mode, [['simple', t('simple')], ['detailed', t('detailed')]], true) +
    '<div class="hr"></div><div class="cap">' + (det() ? t('detailed_desc') : t('simple_desc')) + '</div></div>' +

    '<div class="card c6 pad-lg"><div class="row" style="margin-bottom:18px"><div class="ic">' + ic('globe') + '</div><div><h3>' + t('language') + ' & ' + t('theme') + '</h3></div></div>' +
    segBtns('lang', S.lang, [['th', 'ไทย'], ['en', 'English']], true) + '<div style="height:12px"></div>' +
    segBtns('theme', S.theme, [['system', t('system')], ['light', t('light')], ['dark', t('dark')]], true) + '</div>' +

    '<div class="card c12 pad-lg"><div class="row" style="margin-bottom:18px"><div class="ic">' + ic('heart') + '</div><div><h3>' + t('conditions') + '</h3><div class="tiny">' + t('conditions_sub') + '</div></div></div>' +
    '<div class="row wrapx" style="gap:9px">' + conds.map(function (c) { var on = pr.conditions.indexOf(c) >= 0; return '<button class="chip" data-act="cond" data-v="' + c + '" aria-pressed="' + on + '">' + (on ? ic('check', 13) : '') + t('c_' + c) + '</button>'; }).join('') + '</div></div>' +

    '<div class="card w c12 pad-lg"><div class="row" style="margin-bottom:18px"><div class="ic">' + ic('target') + '</div><h3>' + t('your_targets') + '</h3></div>' +
    [[t('daily_target'), nf(tg.kcal) + ' kcal'], [t('maintenance'), nf(tg.maintenance) + ' kcal'], [t('safety_floor'), nf(tg.floor) + ' kcal'], [t('protein') + ' / ' + t('carbs') + ' / ' + t('fat'), tg.protein_g + ' / ' + tg.carbs_g + ' / ' + tg.fat_g + ' g']]
      .map(function (r) { return '<div class="between trow" style="padding:10px 0"><span class="cap">' + r[0] + '</span><span class="num" style="font-weight:500">' + r[1] + '</span></div>'; }).join('') +
    (!pr.premium ? '<a class="locked" href="#/premium" style="margin-top:12px">' + ic('lock', 14) + '<span class="grow">' + t('protein_goal') + ' \u00b7 ' + t('premium') + '</span><span class="link">' + t('see_premium') + ic('chev', 13) + '</span></a>' :
    '<form id="proteinform" class="trow" style="flex-direction:column;align-items:stretch;gap:8px;padding-top:14px"><div class="between"><span class="cap">' + t('protein_goal') + (tg.protein_custom ? ' <span class="pill blue" style="font-size:11px">' + t('custom_tag') + '</span>' : '') + '</span></div>' +
    '<div class="row" style="gap:8px"><div class="input-wrap grow"><input class="input num" id="pgoal" type="number" min="20" max="300" step="1" value="' + (tg.protein_custom ? tg.protein_g : '') + '" placeholder="' + tg.protein_g + '" aria-label="' + esc(t('protein_goal')) + '"><span class="suffix">' + t('g_per_day') + '</span></div>' +
    '<button class="btn sm" type="submit">' + t('save') + '</button>' + (tg.protein_custom ? '<button class="btn sm ghost" type="button" data-act="pgoal-reset">' + t('use_default') + '</button>' : '') + '</div>' +
    '<div class="tiny">' + t('protein_goal_sub') + '</div></form>') +
    '<div class="tiny" style="margin-top:10px">' + t('targets_note') + '</div></div>' +

    (me.demo ? '<div class="card c12 pad-lg between wrapx demo-card"><div class="row" style="align-items:flex-start;gap:14px"><div class="ic tint-peach">' + ic('bolt') + '</div><div><h3>' + t('demo_title') + '</h3><div class="cap" style="margin-top:4px;max-width:620px">' + t('demo_sub') + '</div>' +
      '<div class="tiny" style="margin-top:6px">' + (me.ai === 'demo' ? t('ai_demo_note') : t('ai_real_note')) + '</div></div></div><button class="btn" data-act="demo-load">' + ic('bolt', 14) + t('demo_load') + '</button></div>' : '') +
    '<form class="card c12 pad-lg" id="allergyform"><div class="row" style="margin-bottom:14px"><div class="ic tint-peach">' + ic('info') + '</div><div><h3>' + t('allergies') + '</h3><div class="tiny">' + t('allergies_sub') + '</div></div></div>' +
    allergyChips('allergy', pr.allergies || []) +
    '<div class="row" style="gap:8px;margin-top:12px"><input class="input grow" id="allergyother" maxlength="120" placeholder="' + esc(t('allergy_other_ph')) + '" aria-label="' + esc(t('allergy_other')) + '" value="' + esc(pr.allergy_other || '') + '">' +
    '<button class="btn sm" type="submit">' + t('save') + '</button></div></form>' +
    '<div class="card w c6 pad-lg"><div class="row" style="margin-bottom:18px"><div class="ic" style="color:var(--care)">' + ic('shield') + '</div><h3>' + t('privacy') + '</h3></div>' +
    '<div class="cap" style="margin-bottom:18px">' + t('delete_all_sub') + '</div><button class="btn danger" data-act="deleteall">' + ic('trash', 14) + t('delete_all') + '</button></div>' +
    '</div></div></div>';
}

/* ---------- Onboarding / profile ---------- */
var COUNTRIES = 'AF AX AL DZ AS AD AO AI AQ AG AR AM AW AU AT AZ BS BH BD BB BY BE BZ BJ BM BT BO BQ BA BW BR IO BN BG BF BI CV KH CM CA KY CF TD CL CN CO KM CG CD CK CR CI HR CU CW CY CZ DK DJ DM DO EC EG SV GQ ER EE SZ ET FK FO FJ FI FR GF PF GA GM GE DE GH GI GR GL GD GP GU GT GG GN GW GY HT VA HN HK HU IS IN ID IR IQ IE IM IL IT JM JP JE JO KZ KE KI KP KR KW KG LA LV LB LS LR LY LI LT LU MO MG MW MY MV ML MT MH MQ MR MU YT MX FM MD MC MN ME MS MA MZ MM NA NR NP NL NC NZ NI NE NG NU NF MK MP NO OM PK PW PS PA PG PY PE PH PN PL PT PR QA RE RO RU RW BL SH KN LC MF PM VC WS SM ST SA SN RS SC SL SG SX SK SI SB SO ZA GS SS ES LK SD SR SJ SE CH SY TW TJ TZ TH TL TG TK TO TT TN TR TM TC TV UG UA AE GB US UM UY UZ VU VE VN VG VI WF EH YE ZM ZW'.split(' ');
var PINNED = ['TH', 'LA', 'MM', 'KH', 'MY', 'VN', 'SG', 'CN', 'JP', 'GB', 'US'];
function countryName(code) {
  try { return new Intl.DisplayNames([S.lang === 'th' ? 'th' : 'en'], { type: 'region' }).of(code); } catch (e) { return code; }
}
function flag(code) {
  return code ? String.fromCodePoint.apply(null, code.split('').map(function (c) { return 127397 + c.charCodeAt(0); })) : '';
}
function countryOptions(sel) {
  var opt = function (c) { return '<option value="' + c + '"' + (sel === c ? ' selected' : '') + '>' + flag(c) + ' ' + esc(countryName(c)) + '</option>'; };
  var rest = COUNTRIES.filter(function (c) { return PINNED.indexOf(c) < 0; })
    .sort(function (a, b) { return countryName(a).localeCompare(countryName(b), S.lang); });
  return '<option value="">' + esc(t('select_nat')) + '</option>' + PINNED.map(opt).join('') + '<option disabled>\u2500\u2500\u2500\u2500\u2500\u2500</option>' + rest.map(opt).join('');
}

function vProfile(first) {
  var p = (S.me && S.me.profile) || {}, pr = (S.me && S.me.prefs) || {};
  var o = S.onb || (S.onb = {
    display_name: pr.display_name || '', sex: p.sex || 'female', age: p.age || '', height_cm: p.height_cm || '', weight_kg: p.weight_kg || '',
    activity_level: p.activity_level || 'light', goal: pr.goal || 'maintain', goal_weight_kg: pr.goal_weight_kg || '', nationality: pr.nationality || (S.lang === 'th' ? 'TH' : ''), err: '',
    allergies: (pr.allergies || []).slice(), allergy_other: pr.allergy_other || ''
  });
  function bad(v, min, max, opt) { if (!o.err) return false; if (opt && (v === '' || v == null)) return false; var n = parseFloat(v); return !(n >= min && n <= max); }
  function num(id, label, val, unit, min, max, step) {
    var inv = bad(val, min, max);
    return '<div class="field"><label for="' + id + '">' + label + '</label><div class="input-wrap"><input class="input num" id="' + id + '" name="' + id + '" type="number" inputmode="decimal" min="' + min + '" max="' + max + '" step="' + (step || 1) + '" value="' + esc(val) + '" required' + (inv ? ' aria-invalid="true"' : '') + '><span class="suffix">' + unit + '</span></div>' +
      (inv ? '<div class="tiny" style="color:var(--care)">' + min + '\u2013' + max + ' ' + unit + '</div>' : '') + '</div>';
  }
  return '<div class="view onb">' +
    '<div style="text-align:center;margin-bottom:30px">' + (first ? '<div class="logo" style="width:56px;height:56px;border-radius:16px;margin:0 auto 18px"></div>' : '') +
    '<h1>' + (first ? t('welcome') : t('edit_profile')) + '</h1>' + (first ? '<div class="sub">' + t('welcome_sub') + '</div>' : '') + '</div>' +
    '<form id="profileform" class="card pad-lg" novalidate><div class="formgrid">' +
    '<div class="field span2"><label for="display_name">' + t('name') + '</label><input class="input" id="display_name" name="display_name" maxlength="40" autocomplete="given-name" value="' + esc(o.display_name) + '"></div>' +
    '<div class="field"><label for="nationality">' + t('nationality') + '</label><select class="input" id="nationality" name="nationality" autocomplete="country">' + countryOptions(o.nationality) + '</select></div>' +
    num('age', t('age'), o.age, t('yrs'), 18, 100) +
    '<div class="field span2"><span class="lbl">' + t('sex') + '</span>' + segBtns('onb-sex', o.sex, [['female', t('female')], ['male', t('male')], ['other', t('other')]], true) + '</div>' +
    num('height_cm', t('height'), o.height_cm, t('cm'), 100, 230, 0.5) +
    num('weight_kg', t('weight'), o.weight_kg, t('kg'), 30, 250, 0.1) +
    '<div class="field"><label for="activity_level">' + t('activity_lvl') + '</label><select class="input" id="activity_level" name="activity_level">' +
    [['sedentary', 'sedentary'], ['light', 'lightly'], ['moderate', 'moderate_a'], ['active', 'active_a']].map(function (a) { return '<option value="' + a[0] + '"' + (o.activity_level === a[0] ? ' selected' : '') + '>' + t(a[1]) + '</option>'; }).join('') + '</select></div>' +
    '<div class="field span2"><span class="lbl">' + t('your_goal') + '</span>' + segBtns('onb-goal', o.goal, [['lose', t('lose')], ['maintain', t('maintain')], ['gain', t('gain')]], true) + '</div>' +
    '<div class="field span2"><label for="goal_weight_kg">' + t('goal_w_opt') + '</label><div class="input-wrap"><input class="input num" id="goal_weight_kg" name="goal_weight_kg" type="number" inputmode="decimal" min="30" max="250" step="0.1" value="' + esc(o.goal_weight_kg) + '"' + (bad(o.goal_weight_kg, 30, 250, true) ? ' aria-invalid="true"' : '') + '><span class="suffix">' + t('kg') + '</span></div></div>' +
    '<div class="field span2"><span class="lbl">' + t('allergies') + '</span><div class="tiny" style="margin-bottom:4px">' + t('allergies_sub') + '</div>' + allergyChips('onb-allergy', o.allergies) +
    '<input class="input" name="allergy_other" maxlength="120" style="margin-top:8px" placeholder="' + esc(t('allergy_other_ph')) + '" aria-label="' + esc(t('allergy_other')) + '" value="' + esc(o.allergy_other) + '"></div>' +
    '</div>' + (o.err ? '<div class="err" role="alert">' + esc(o.err) + '</div>' : '') +
    '<div class="row" style="gap:12px;margin-top:26px"><button class="btn lg" type="submit"' + (S.busy ? ' disabled' : '') + '>' + (S.busy ? '<span class="spin"></span>' : '') + (first ? t('get_started') : t('save_profile')) + '</button>' +
    (first ? '' : '<a class="btn lg ghost" href="#/settings">' + t('cancel') + '</a>') + '</div>' +
    '<div class="tiny" style="margin-top:18px">' + ic('shield', 12) + ' ' + t('targets_note') + '</div></form>' +
    (first && S.me && S.me.demo ? '<div style="text-align:center;margin-top:18px"><button class="btn ghost" data-act="demo-load">' + ic('bolt', 14) + t('demo_skip') + '</button></div>' : '') + '</div>';
}

/* ------------------------------------------------------------------ *
 * Modals
 * ------------------------------------------------------------------ */
function mWeight() {
  var w = S.weights && S.weights.items, last = w && w.length ? w[w.length - 1].weight_kg : (S.me.profile ? S.me.profile.weight_kg : 60);
  S.tmpW = S.tmpW || last;
  return modalHead(t('log_weight'), t('last_entry', { w: f1(last) })) +
    '<div style="text-align:center;padding:6px 0 18px"><div class="num" style="font-size:64px;font-weight:700;letter-spacing:-.05em" id="wval">' + f1(S.tmpW) + '</div><div class="cap">' + t('kg') + '</div></div>' +
    '<input class="sl" type="range" min="' + Math.max(30, Math.floor(last - 10)) + '" max="' + Math.min(250, Math.ceil(last + 10)) + '" step="0.1" value="' + S.tmpW + '" data-wsl="1" aria-label="' + esc(t('weight')) + '">' +
    '<div class="row" style="justify-content:center;gap:10px;margin-top:14px"><button class="btn sm ghost" data-act="wstep" data-v="-0.1">\u2212 0.1</button><button class="btn sm ghost" data-act="wstep" data-v="0.1">+ 0.1</button></div>' +
    '<div class="hr"></div><div class="row" style="gap:10px"><button class="btn" data-act="saveweight">' + t('save_entry') + '</button><button class="btn ghost" data-act="closemodal">' + t('cancel') + '</button></div>';
}
function mGoal() {
  var g = S.weights.goal_weight_kg || '';
  return modalHead(t('set_goal_w'), '') + '<form id="goalform"><div class="field"><label for="gw">' + t('goal_weight') + '</label><div class="input-wrap"><input class="input num" id="gw" type="number" min="30" max="250" step="0.1" value="' + esc(g) + '" autofocus required><span class="suffix">' + t('kg') + '</span></div></div>' +
    '<div class="hr"></div><div class="row" style="gap:10px"><button class="btn" type="submit">' + t('save') + '</button><button class="btn ghost" type="button" data-act="closemodal">' + t('cancel') + '</button></div></form>';
}
function mCustom() {
  return modalHead(t('add_custom'), t('disclaimer')) + '<form id="customform"><div class="formgrid">' +
    '<div class="field span2"><label for="cn">' + t('item_name') + '</label><input class="input" id="cn" maxlength="120" required autofocus></div>' +
    '<div class="field"><label for="ck">kcal</label><input class="input num" id="ck" type="number" min="0" max="6000" required></div>' +
    '<div class="field"><label for="cg">' + t('grams') + '</label><input class="input num" id="cg" type="number" min="0" max="5000" placeholder="250"></div>' +
    '<div class="field"><label for="cp">' + t('protein') + ' (g)</label><input class="input num" id="cp" type="number" min="0" max="500" value="0"></div>' +
    '<div class="field"><label for="cc">' + t('carbs') + ' (g)</label><input class="input num" id="cc" type="number" min="0" max="1000" value="0"></div>' +
    '<div class="field"><label for="cf">' + t('fat') + ' (g)</label><input class="input num" id="cf" type="number" min="0" max="500" value="0"></div>' +
    '</div><div class="hr"></div><div class="row" style="gap:10px"><button class="btn" type="submit">' + ic('plus', 14) + t('add') + '</button><button class="btn ghost" type="button" data-act="closemodal">' + t('cancel') + '</button></div></form>';
}
function mCamera() {
  return modalHead(t('capture'), t('camera_permission')) +
    '<video id="meal-camera-video" class="camera-preview" autoplay playsinline muted aria-label="' + esc(t('capture')) + '"></video>' +
    '<div id="meal-camera-status" class="tiny" role="status" style="margin-top:8px">' + t('camera_starting') + '</div>' +
    '<canvas id="meal-camera-canvas" hidden></canvas>' +
    '<div class="row wrapx" style="gap:10px;margin-top:16px"><button class="btn" id="camera-capture" data-act="capture-camera" disabled>' + ic('cam', 15) + t('capture_photo') + '</button>' +
    '<button class="btn ghost" data-act="closemodal">' + t('cancel') + '</button></div>';
}
function mConfirmDelete() {
  return '<div style="text-align:center"><div class="ic" style="margin:0 auto 16px;width:52px;height:52px;border-radius:16px;color:var(--care);background:var(--care-soft)">' + ic('trash', 22) + '</div>' +
    '<h3 style="font-size:22px">' + t('delete_all_q') + '</h3><div class="cap" style="margin:10px 0 24px">' + t('delete_all_sub') + '</div>' +
    '<div class="row" style="gap:10px;justify-content:center"><button class="btn solid-danger" data-act="dodelete">' + t('delete_forever') + '</button><button class="btn ghost" data-act="closemodal">' + t('cancel') + '</button></div></div>';
}
function renderModal() {
  var m = S.modal;
  if (!m) { document.getElementById('modal').innerHTML = ''; return; }
  if (m === 'photo') { openModal(modalHead(esc(S.photoView.cap), '') + '<img class="photo-big" src="' + esc(S.photoView.url) + '" alt="' + esc(S.photoView.cap) + '">' + (S.photoView.credit ? '<div class="tiny" style="margin-top:8px">' + esc(S.photoView.credit) + '</div>' : ''), true, S.photoView.cap); return; }
  if (m === 'camera') openModal(mCamera(), true, t('capture'));
  else if (m === 'weight') openModal(mWeight(), false, t('log_weight'));
  else if (m === 'goal') openModal(mGoal(), false, t('set_goal_w'));
  else if (m === 'custom') openModal(mCustom(), false, t('add_custom'));
  else if (m === 'delete') openModal(mConfirmDelete(), false, t('delete_all_q'));
  else if (m === 'exercise') openModal(mExercise(), true, t('log_exercise'));
  else if (m === 'padd') openModal(mPlanAdd(), false, t('add_to_plan'));
  else if (m === 'ptarget') openModal(mPlanTarget(), false, t('day_target'));
}

/* ------------------------------------------------------------------ *
 * Router + render
 * ------------------------------------------------------------------ */
var VIEWS = { buddy: vBuddy, premium: vPremium, report: function () { return S.me.prefs.premium ? vReport() : vPremium(); }, circle: vCircle, today: vToday, log: vLog, history: vHistory, exercise: vExercise, plan: vPlan, settings: vSettings, profile: function () { return vProfile(false); } };
function route() {
  var v = (location.hash.replace(/^#\/?/, '') || 'today').split('?')[0];
  if (ALIAS[v]) { location.replace('#/' + ALIAS[v]); return; }
  if (!VIEWS[v]) v = 'today';
  var changed = v !== S.view;
  S.view = v;
  if (v !== 'profile') S.onb = null;
  if (!S.me.onboarded) { render(); return; }
  var loader = LOADERS[v];
  var needsSkeleton = (v === 'today' && !S.today) || (v === 'history' && (!S.hist || !S.dayView || !S.weights)) || (v === 'exercise' && !S.ex) || (v === 'plan' && !S.plan);
  if (needsSkeleton) { document.getElementById('view').innerHTML = skeleton(); chrome(); }
  Promise.resolve(loader ? loader() : null).then(function () { render(changed); }).catch(function (e) { toast(errMsg(e), true); render(changed); });
}
function render(scrollTop) {
  applyTheme(); chrome();
  var html;
  try {
    if (!S.me.onboarded) html = vProfile(true);
    else html = VIEWS[S.view]();
  } catch (e) { console.error(e); html = skeleton(); }
  var view = document.getElementById('view');
  view.innerHTML = html;
  if (scrollTop) { window.scrollTo(0, 0); view.focus({ preventScroll: true }); }
  bindDrop();
  renderModal();
  if (S.scrollTo) { var target = document.getElementById(S.scrollTo); S.scrollTo = null; if (target) target.scrollIntoView({ block: 'start' }); }
}
function go(h) { if (location.hash === h) route(); else location.hash = h; }
function refreshToday() { return loadDay().then(function () { chrome(); }); }

/* ------------------------------------------------------------------ *
 * Scan flow
 * ------------------------------------------------------------------ */
function readPreview(file) {
  return new Promise(function (res) {
    var r = new FileReader(); r.onload = function () { res(r.result); }; r.onerror = function () { res(null); }; r.readAsDataURL(file);
  });
}
function stopMealCamera() {
  var stream = S.cameraStream;
  if (!stream) return;
  S.cameraStream = null;
  stream.getTracks().forEach(function (track) { track.stop(); });
  var video = document.getElementById('meal-camera-video');
  if (video) { video.pause(); video.srcObject = null; }
}
function startMealCamera() {
  if (!window.isSecureContext) {
    toast(t('camera_secure'), true); return;
  }
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    toast(t('camera_unavailable'), true); return;
  }
  S.modal = 'camera';
  renderModal();
  navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: 'environment' } }, audio: false })
    .then(function (stream) {
      if (S.modal !== 'camera') { stream.getTracks().forEach(function (track) { track.stop(); }); return; }
      S.cameraStream = stream;
      var video = document.getElementById('meal-camera-video');
      if (!video) { stopMealCamera(); closeModal(); return; }
      function enablePreview() {
        var playing;
        try { playing = video.play(); } catch (e) { stopMealCamera(); closeModal(); toast(t('camera_unavailable'), true); return; }
        var ready = function () {
          var status = document.getElementById('meal-camera-status');
          var capture = document.getElementById('camera-capture');
          if (status) status.textContent = '';
          if (capture) capture.disabled = false;
        };
        if (playing && playing.then) playing.then(ready).catch(function () { stopMealCamera(); closeModal(); toast(t('camera_unavailable'), true); });
        else ready();
      }
      video.addEventListener('loadedmetadata', enablePreview, { once: true });
      video.srcObject = stream;
      if (video.readyState >= 1) enablePreview();
    })
    .catch(function (error) {
      if (S.modal !== 'camera') return;
      closeModal();
      toast(error && (error.name === 'NotAllowedError' || error.name === 'PermissionDeniedError')
        ? t('camera_denied') : t('camera_unavailable'), true);
    });
}
function captureMealCamera() {
  var video = document.getElementById('meal-camera-video');
  var canvas = document.getElementById('meal-camera-canvas');
  var button = document.getElementById('camera-capture');
  if (!video || !canvas || !video.videoWidth || !video.videoHeight) return;
  if (button) button.disabled = true;
  var scale = Math.min(1, 1600 / Math.max(video.videoWidth, video.videoHeight));
  canvas.width = Math.round(video.videoWidth * scale);
  canvas.height = Math.round(video.videoHeight * scale);
  canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);
  canvas.toBlob(function (blob) {
    if (!blob) {
      if (button) button.disabled = false;
      toast(t('scan_failed'), true); return;
    }
    stopMealCamera(); closeModal(); scanFood(blob);
  }, 'image/jpeg', 0.86);
}
function downscale(file) {
  /* Shrink big phone photos before upload: faster, cheaper, still plenty for the model. */
  return new Promise(function (res) {
    if (!/^image\/(jpeg|png|webp)$/.test(file.type)) return res(file);
    var img = new Image(), url = URL.createObjectURL(file);
    img.onload = function () {
      var max = 1600, s = Math.min(1, max / Math.max(img.width, img.height));
      if (s === 1 && file.size < 2.5e6) { URL.revokeObjectURL(url); return res(file); }
      var c = document.createElement('canvas'); c.width = Math.round(img.width * s); c.height = Math.round(img.height * s);
      c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(url);
      c.toBlob(function (b) { res(b || file); }, 'image/jpeg', 0.86);
    };
    img.onerror = function () { URL.revokeObjectURL(url); res(file); };
    img.src = url;
  });
}
function applyEstimate(res) {
  var sc = S.scan;
  if (!res.is_food || !res.items.length) { sc.stage = 'idle'; render(); toast(sc.descr ? t('not_food_text') : t('not_food'), true); return; }
  sc.items = res.items.map(function (it) {
    return { name_en: it.name_en, name_th: it.name_th, source: it.source, catalog_match: it.catalog_match, grams: it.grams || 0, pct: 100, allergens: it.allergens || [],
      base: { grams: it.grams || 0, kcal: it.kcal, protein_g: it.protein_g, carbs_g: it.carbs_g, fat_g: it.fat_g } };
  });
  sc.confidence = res.confidence; sc.notes = res.notes; resetPlateTips(sc); sc.stage = 'review'; render(true);
}
function estimateFailed(e) {
  S.scan.stage = 'idle'; render();
  toast(e && e.status === 503 ? t('scan_off') : t('scan_failed'), true);
}
function scanFood(file) {
  var sc = S.scan;
  sc.descr = null;
  Promise.all([readPreview(file), downscale(file)]).then(function (r) {
    sc.photo = r[0]; sc.photoBlob = r[1]; sc.stage = 'analyzing'; render(true);
    var fd = new FormData(); fd.append('file', r[1], 'meal.jpg');
    return api('/scan', { method: 'POST', body: fd });
  }).then(applyEstimate).catch(estimateFailed);
}
function describeMeal(text) {
  var sc = S.scan; text = (text || '').trim();
  if (text.length < 2) return;
  sc.descr = text; sc.draft = ''; sc.photo = null; sc.photoBlob = null; sc.items = []; sc.stage = 'analyzing'; render(true);
  api('/estimate', { method: 'POST', body: { text: text } }).then(applyEstimate).catch(estimateFailed);
}
function plateItemsPayload() {
  return S.scan.items.map(function (it) {
    var f = itemFactor(it);
    return { name_en: it.name_en || it.name_th, name_th: it.name_th || null, grams: it.base.grams ? Math.round(it.grams) : null, kcal: Math.round(it.base.kcal * f * 10) / 10,
      protein_g: Math.round(it.base.protein_g * f * 10) / 10, carbs_g: Math.round(it.base.carbs_g * f * 10) / 10, fat_g: Math.round(it.base.fat_g * f * 10) / 10, source: it.source || 'manual' };
  });
}
function resetPlateTips(sc) {
  sc.coach = null; sc.coachRequest = null;
  sc.swapsOpen = false; sc.swapGoal = null; sc.swapDraft = null;
}

function addSearchFood(f) {
  resetPlateTips(S.scan);
  S.scan.items.push({ name_en: f.name_en, name_th: f.name_th, source: f.where === 'Thai food table' ? 'thai_table' : 'ai_estimate',
    grams: f.grams || 0, pct: 100, allergens: f.allergens || [],
    base: { grams: f.grams || 0, kcal: f.kcal, protein_g: f.protein_g, carbs_g: f.carbs_g, fat_g: f.fat_g } });
  S.scan.stage = 'review';
}
function addDishToPlate(d) {
  var g = 250;
  resetPlateTips(S.scan);
  S.scan.items.push({ name_en: d.name_en, name_th: d.name_th, source: 'thai_table', grams: g, pct: 100, allergens: d.allergens || [],
    base: { grams: 100, kcal: d.per_100g.kcal, protein_g: d.per_100g.protein_g || 0, carbs_g: d.per_100g.carbs_g || 0, fat_g: d.per_100g.fat_g || 0 } });
  S.scan.stage = 'review';
}
var searchTimer = null;
function doSearch(q) {
  S.scan.q = q;
  clearTimeout(searchTimer);
  searchTimer = setTimeout(function () {
    var p = q.trim() ? api('/foods?limit=15&q=' + encodeURIComponent(q.trim())) : Promise.resolve(null);
    p.then(function (r) {
      S.scan.results = r ? r.items : null;
      var el = document.getElementById('foodres'); if (el) el.innerHTML = foodList(S.scan.results || S.scan.popular || []);
    }).catch(function () {});
  }, 180);
}
function updatePlateLive() {
  var tt = plateTotals(), tg = S.today ? S.today.targets.kcal : S.me.targets.kcal, score = mealScore(tt.kcal, tt.protein_g, tt.carbs_g, tt.fat_g, tg);
  var ps = document.getElementById('pscore'); if (ps) { ps.textContent = score; ps.style.color = bc(score); var ring = ps.closest('[role="img"]').querySelectorAll('circle')[1]; var c = +ring.getAttribute('stroke-dasharray'); ring.setAttribute('stroke-dashoffset', (c * (1 - score / 100)).toFixed(1)); ring.setAttribute('stroke', bc(score)); }
  var pl = document.getElementById('plabel'); if (pl) pl.innerHTML = '<span class="pill ' + bk(score) + '">' + bl(score) + '</span>';
  var pt = document.getElementById('ptot'); if (pt) pt.textContent = det() ? nf(tt.kcal) + ' kcal' : bl(score);
  var pm = document.getElementById('pmac'); if (pm) pm.innerHTML = macroLine(tt);
}
function bindDrop() {
  var el = document.getElementById('drop'); if (!el) return;
  ['dragenter', 'dragover'].forEach(function (ev) { el.addEventListener(ev, function (e) { e.preventDefault(); el.classList.add('drag'); }); });
  ['dragleave', 'drop'].forEach(function (ev) { el.addEventListener(ev, function (e) { e.preventDefault(); el.classList.remove('drag'); }); });
  el.addEventListener('drop', function (e) { var f = e.dataTransfer.files && e.dataTransfer.files[0]; if (f && /^image\//.test(f.type)) scanFood(f); });
}

/* ------------------------------------------------------------------ *
 * Events
 * ------------------------------------------------------------------ */
function bindScanInput(id) {
  document.getElementById(id).addEventListener('change', function (e) {
    var f = e.target.files && e.target.files[0]; e.target.value = '';
    if (f) scanFood(f);
  });
}
bindScanInput('file-upload');

document.addEventListener('click', function (e) {
  if (e.target.closest('[data-stop]') && !e.target.closest('[data-act]')) return;
  var el = e.target.closest('[data-act]'); if (!el) return;
  var a = el.getAttribute('data-act'), v = el.getAttribute('data-v');
  if (a === 'closemodal' && el.classList.contains('ovl') && e.target !== el) return;
  var sc = S.scan;

  switch (a) {
    case 'closemodal': closeModal(); return;
    case 'go-scan':
      sc.stage = 'idle'; sc.items = []; sc.photo = null; sc.photoBlob = null; sc.confidence = null; sc.notes = ''; sc.descr = null; resetPlateTips(sc);
      sc.date = el.getAttribute('data-date');
      sc.slot = el.getAttribute('data-slot') || guessSlot();
      if (S.view === 'log') { render(true); return; }
      location.hash = '#/log'; return;
    case 'go-search':
      if (S.view !== 'log') { sc.stage = 'idle'; sc.items = []; location.hash = '#/log'; }
      else { sc.stage = 'idle'; render(); }
      setTimeout(function () { var q = document.getElementById('foodq'); if (q) q.focus(); }, 60); return;
    case 'go-trends':
      S.scrollTo = 'weight'; go('#/history'); return;
    case 'takephoto': startMealCamera(); return;
    case 'uploadphoto': document.getElementById('file-upload').click(); return;
    case 'capture-camera': captureMealCamera(); return;
    case 'pickfood':
      var list = sc.results || sc.popular || []; var d = list[+el.getAttribute('data-i')];
      if (d) { addDishToPlate(d); render(true); toast(t('added')); } return;
    case 'custom': S.modal = 'custom'; renderModal(); return;
    case 'rmitem': sc.items.splice(+el.getAttribute('data-i'), 1); resetPlateTips(sc); render(); return;
    case 'rescan': sc.stage = 'idle'; sc.items = []; sc.photo = null; sc.photoBlob = null; sc.confidence = null; sc.notes = ''; sc.descr = null; resetPlateTips(sc); render(true); return;
    case 'describe-q': describeMeal(sc.q); return;
    case 'coach':
      if (sc.coach === 'loading' || !sc.items.length) return;
      sc.swapsOpen = true;
      if (!S.me.scan_available) { render(); return; }
      var coachInput = plateItemsPayload(), coachRequest = {};
      sc.coachRequest = coachRequest;
      sc.coach = 'loading'; render();
      api('/coach', { method: 'POST', body: { lang: S.lang, items: coachInput } })
        .then(function (r) { if (sc.coachRequest === coachRequest) { sc.coach = r; refreshCoachDetails(); } })
        .catch(function () {
          if (sc.coachRequest === coachRequest) { sc.coach = null; refreshCoachDetails(); toast(t('coach_failed'), true); }
        });
      return;
    case 'swap-goal':
      sc.swapGoal = v; sc.swapDraft = null; render();
      var goalControl = document.querySelector('[data-act="swap-goal"][aria-pressed="true"]');
      if (goalControl) goalControl.focus({ preventScroll: true });
      return;
    case 'slot': sc.slot = v; render(); return;
    case 'savemeal':
      if (!sc.items.length || S.busy) return;
      var mealDateInput = document.getElementById('mealdate');
      if (!mealDateInput.reportValidity()) return;
      var savedDate = mealDateInput.value, pastMeal = savedDate < nowParts().date;
      var mealItems = plateItemsPayload();
      if (v === 'swap') {
        if (!sc.swapsOpen) return;
        mealItems = plateWithSwap(mealItems);
        if (!mealItems) return;
      }
      var mealPayload = { slot: sc.slot, items: mealItems };
      if (pastMeal) {
        var mealTimes = { breakfast: '08:00', lunch: '12:00', dinner: '19:00', snack: '15:00' };
        mealPayload.eaten_at = zonedToUtc(savedDate, mealTimes[sc.slot]).toISOString();
      }
      S.busy = true; render();
      api('/log', { method: 'POST', body: mealPayload }).then(function (r) {
        if (!sc.photoBlob || !r || !r.ids || !r.ids.length) return r;
        var fd = new FormData(); fd.append('file', sc.photoBlob, 'meal.jpg'); fd.append('entry_ids', r.ids.join(','));
        return api('/log/photo', { method: 'POST', body: fd }).catch(function () { return r; });
      }).then(function () {
        S.busy = false; sc.stage = 'idle'; sc.items = []; sc.photo = null; sc.photoBlob = null; S.circle = null; sc.confidence = null; sc.notes = ''; sc.descr = null; resetPlateTips(sc); sc.slot = guessSlot(); sc.date = null;
        S.today = null; S.dayView = null; S.diaryDate = pastMeal ? savedDate : null;
        S.macroDate = savedDate; S.hist = null; if (pastMeal) S.scrollTo = 'day';
        toast(t('meal_logged')); go('#/history');
      }).catch(function (err) { S.busy = false; render(); toast(errMsg(err), true); });
      return;
    case 'delmeal':
      api('/log/' + v, { method: 'DELETE' }).then(function () {
        toast(t('meal_removed')); S.hist = null;
        return Promise.all([loadDay(), S.diaryDate ? loadDay(S.diaryDate) : null, S.view === 'history' ? loadHist() : null]);
      }).then(function () { render(); }).catch(function (err) { toast(errMsg(err), true); });
      return;
    case 'day':
    case 'pickday':
      var cur = S.dayView ? S.dayView.date : null;
      S.diaryDate = a === 'pickday' ? v : +v === 0 || !cur ? null : addDays(cur, +v);
      if (S.today && S.diaryDate && S.diaryDate >= S.today.date) S.diaryDate = null;
      var fromBar = a === 'pickday';
      loadDay(S.diaryDate).then(function () {
        render();
        if (fromBar) {
          var bar = document.querySelector('.hit[data-v="' + v + '"]'); if (bar && bar.focus) bar.focus({ preventScroll: true });
          var dh = document.getElementById('day'); if (dh && dh.getBoundingClientRect().top > window.innerHeight * 0.6) dh.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' });
        }
      }).catch(function (err) { toast(errMsg(err), true); });
      return;
    case 'macro':
    case 'macro-day':
      if (a === 'macro') S.macro = v;
      else S.macroDate = v;
      render();
      var selectedMacroControl = document.querySelector('.macro-week [data-act="' + a + '"][aria-pressed="true"]');
      if (selectedMacroControl) selectedMacroControl.focus({ preventScroll: true });
      return;
    case 'hist': S.histDays = +v; loadHist().then(function () { render(); }); return;
    case 'logweight': S.tmpW = null; (S.weights ? Promise.resolve() : loadWeights()).then(function () { S.modal = 'weight'; renderModal(); }); return;
    case 'wstep': S.tmpW = Math.round((S.tmpW + +v) * 10) / 10; document.getElementById('wval').textContent = f1(S.tmpW); document.querySelector('[data-wsl]').value = S.tmpW; return;
    case 'saveweight':
      api('/weights', { method: 'POST', body: { weight_kg: S.tmpW } }).then(function (r) {
        S.weights = r; S.tmpW = null; closeModal(); toast(t('weight_logged')); return loadMe();
      }).then(function () { render(); }).catch(function (err) { toast(errMsg(err), true); });
      return;
    case 'editgoal': S.modal = 'goal'; renderModal(); return;
    case 'delweight':
      api('/weights/' + v, { method: 'DELETE' }).then(function (r) { S.weights = r; render(); }).catch(function (err) { toast(errMsg(err), true); });
      return;
    case 'delsupplement':
      api('/supplements/' + v, { method: 'DELETE' }).then(function () { return loadIntake(); })
        .then(function () { render(); }).catch(function (err) { toast(errMsg(err), true); });
      return;
    case 'pweek':
      var ns = addDays(S.plan.start, +v); if (S.today && ns < S.today.date) ns = S.today.date;
      S.planStart = ns; loadPlan().then(function () { render(); }); return;
    case 'pgen':
      if (S.busy) return; S.busy = true; render();
      api('/plan/generate', { method: 'POST', body: { dates: S.plan.days.map(function (d) { return d.date; }) } })
        .then(function (r) { S.busy = false; return reloadPlan(t('generated', { n: r.filled })); })
        .catch(function (err) { S.busy = false; render(); toast(errMsg(err), true); });
      return;
    case 'pshuffle':
      api('/plan/generate', { method: 'POST', body: { dates: [v], replace: true } }).then(function () { return reloadPlan(); }).catch(function (err) { toast(errMsg(err), true); });
      return;
    case 'pdel':
      api('/plan/items/' + v, { method: 'DELETE' }).then(function () { return reloadPlan(t('plan_removed')); }).catch(function (err) { toast(errMsg(err), true); });
      return;
    case 'plog':
      api('/plan/items/' + v + '/log', { method: 'POST' }).then(function () { S.hist = null; return Promise.all([S.plan ? loadPlan() : null, loadDay()]); })
        .then(function () { toast(t('planned_logged')); render(); }).catch(function (err) { toast(errMsg(err), true); });
      return;
    case 'padd':
      (S.scan.popular ? Promise.resolve() : loadPopular()).then(function () { S.pAdd = { date: v, slot: guessSlot(), q: '', results: null, pick: null, grams: 250 }; S.modal = 'padd'; renderModal(); });
      return;
    case 'pslot': S.pAdd.slot = v; renderModal(); return;
    case 'ppick': S.pAdd.pick = (S.pAdd.results || S.scan.popular || [])[+el.getAttribute('data-i')]; S.pAdd.grams = 250; renderModal(); return;
    case 'punpick': S.pAdd.pick = null; renderModal(); return;
    case 'padddo':
      var pa = S.pAdd, pp = pa.pick.per_100g, pf = pa.grams / 100;
      api('/plan/items', { method: 'POST', body: { date: pa.date, slot: pa.slot, items: [{ name_en: pa.pick.name_en, name_th: pa.pick.name_th, grams: pa.grams,
        kcal: Math.round(pp.kcal * pf * 10) / 10, protein_g: Math.round((pp.protein_g || 0) * pf * 10) / 10, carbs_g: Math.round((pp.carbs_g || 0) * pf * 10) / 10,
        fat_g: Math.round((pp.fat_g || 0) * pf * 10) / 10, source: 'thai_table' }] } })
        .then(function () { closeModal(); return reloadPlan(t('plan_added')); }).catch(function (err) { toast(errMsg(err), true); });
      return;
    case 'ptarget':
      var dd = S.plan.days.filter(function (x) { return x.date === v; })[0];
      S.pTarget = { date: v, value: dd.target, custom: dd.target_custom }; S.modal = 'ptarget'; renderModal(); return;
    case 'ptsave':
    case 'ptreset':
      api('/plan/days/' + S.pTarget.date + '/target', { method: 'PUT', body: { target_kcal: a === 'ptreset' ? null : S.pTarget.value } })
        .then(function () { closeModal(); return reloadPlan(); }).catch(function (err) { toast(err.status === 422 ? t('err_range') : errMsg(err), true); });
      return;
    case 'demo-load':
      if (S.me.onboarded && !window.confirm(t('demo_confirm'))) return;
      S.busy = true;
      api('/demo/load', { method: 'POST' }).then(function (me) {
        S.busy = false; S.me = me; S.today = S.dayView = S.hist = S.weights = S.ex = S.plan = S.circle = S.report = S.micros = S.game = null; S.planStart = null; S.diaryDate = null;
        toast(t('demo_loaded')); location.hash === '#/today' ? route() : go('#/today');
      }).catch(function (err) { S.busy = false; toast(errMsg(err), true); });
      return;
    case 'style':
      api('/game/style', { method: 'PUT', body: { style: v } }).then(function (r) { S.game = r; S.today = null; return loadDay(); }).then(function () { render(); }).catch(function (err) { toast(errMsg(err), true); });
      return;
    case 'premium-on':
      api('/premium/activate', { method: 'POST', body: { plan: 'monthly' } }).then(function (r) { S.premium = r; return loadMe(); })
        .then(function () { S.today = null; S.game = null; toast(t('premium_on')); go('#/report'); }).catch(function (err) { toast(errMsg(err), true); });
      return;
    case 'premium-cancel':
      api('/premium/cancel', { method: 'POST' }).then(function (r) { S.premium = r; S.report = null; S.micros = null; return loadMe(); })
        .then(function () { S.today = null; toast(t('premium_off')); render(true); }).catch(function (err) { toast(errMsg(err), true); });
      return;
    case 'repdays': S.repDays = +v; S.micros = null; api('/report?days=' + v).then(function (r) { S.report = r; render(); }); return;
    case 'print': window.print(); return;
    case 'micros':
      if (S.micros === 'loading') return;
      S.micros = 'loading'; render();
      api('/report/micros', { method: 'POST', body: { days: S.repDays || 7 } }).then(function (r) { S.micros = r; render(); })
        .catch(function (e) { S.micros = null; render(); toast(e && e.status === 503 ? t('micros_off') : e && e.status === 409 ? t('micros_none') : t('micros_failed'), true); });
      return;
    case 'idea':
      sc.stage = 'idle'; sc.items = []; sc.q = v; sc.results = null; sc.descr = null; resetPlateTips(sc);
      go('#/log'); setTimeout(function () { var q = document.getElementById('foodq'); if (q) { q.value = v; doSearch(v); } }, 150); return;
    case 'pgoal-reset':
      api('/prefs', { method: 'PATCH', body: { protein_goal_g: 0 } }).then(function (me) { S.me = me; S.today = null; return loadDay(); }).then(function () { toast(t('protein_saved')); render(); }).catch(function (err) { toast(errMsg(err), true); });
      return;
    case 'copycode':
      var code = S.circle.circle.code;
      (navigator.clipboard ? navigator.clipboard.writeText(code) : Promise.reject()).then(function () { toast(t('copied')); }).catch(function () { toast(code); });
      return;
    case 'cheer':
      api('/circle/cheer', { method: 'POST', body: { member: el.getAttribute('data-member'), emoji: v } }).then(function (r) { S.circle = r; toast(t('cheer_sent') + ' ' + v); render(); }).catch(circleErr);
      return;
    case 'circle-share':
      api('/circle/me', { method: 'PATCH', body: { share_meals: !S.circle.circle.share_meals } }).then(function (r) { S.circle = r; render(); }).catch(circleErr);
      return;
    case 'circle-leave':
      if (!window.confirm(t('leave_q'))) return;
      api('/circle/leave', { method: 'POST' }).then(function (r) { S.circle = r; render(true); }).catch(circleErr);
      return;
    case 'logex': S.exForm = newExForm(); S.modal = 'exercise'; renderModal(); return;
    case 'exset': syncEx(); S.exForm[el.getAttribute('data-k')] = el.getAttribute('data-k') === 'minutes' ? +v : v; renderModal(); return;
    case 'exint': syncEx(); S.exForm.intensity = v; renderModal(); return;
    case 'exdays': S.exDays = +v; loadExercise().then(function () { render(); }); return;
    case 'delex':
      api('/exercise/' + v, { method: 'DELETE' }).then(function () { toast(t('ex_removed')); return refreshAfterExercise(); }).catch(function (err) { toast(errMsg(err), true); });
      return;
    case 'mode':
    case 'cond':
      var body = {};
      if (a === 'mode') body.display_mode = v;
      else { var cs = S.me.prefs.conditions.slice(), ix = cs.indexOf(v); if (ix >= 0) cs.splice(ix, 1); else cs.push(v); body.conditions = cs; }
      api('/prefs', { method: 'PATCH', body: body }).then(function (me) { S.me = me; render(); }).catch(function (err) { toast(errMsg(err), true); });
      return;
    case 'lang':
      S.lang = v; store('gindee.lang', v); applyTheme();
      if (S.me && S.me.onboarded) api('/prefs', { method: 'PATCH', body: { lang: v } }).catch(function () {});
      render(); return;
    case 'theme': S.theme = v; store('gindee.theme', v); render(); return;
    case 'deleteall': S.modal = 'delete'; renderModal(); return;
    case 'dodelete':
      api('/me', { method: 'DELETE' }).then(function () {
        closeModal(); toast(t('deleted'));
        DEVICE_ID = uuid(); store('gindee.uid', DEVICE_ID);
        S.today = S.dayView = S.hist = S.weights = S.ex = S.plan = null; S.planStart = null;
        return loadMe();
      }).then(function () { location.hash = '#/today'; render(true); }).catch(function (err) { toast(errMsg(err), true); });
      return;
    case 'onb-sex': syncOnb(); S.onb.sex = v; render(); return;
    case 'onb-goal': syncOnb(); S.onb.goal = v; render(); return;
    case 'onb-allergy':
      syncOnb(); var oi = S.onb.allergies.indexOf(v); if (oi >= 0) S.onb.allergies.splice(oi, 1); else S.onb.allergies.push(v); render(); return;
    case 'allergy':
      var mine = (S.me.prefs.allergies || []).slice(), ai = mine.indexOf(v); if (ai >= 0) mine.splice(ai, 1); else mine.push(v);
      api('/prefs', { method: 'PATCH', body: { allergies: mine } }).then(function (me) { S.me = me; S.today = null; S.fsearch = null; render(); }).catch(function (err) { toast(errMsg(err), true); });
      return;
    case 'photo':
      S.modal = 'photo'; S.photoView = { url: v, cap: el.getAttribute('data-cap') || '', credit: el.getAttribute('data-credit') || '' }; renderModal(); return;
    case 'fs-cat': S.fsearch.cat = v; render(); return;
    case 'fs-add':
      var ff = S.fsearch && S.fsearch.res && S.fsearch.res.items[+v];
      if (ff) { addSearchFood(ff); render(true); toast(t('added')); } return;
  }
});

function syncEx() {
  if (!S.exForm) return;
  document.querySelectorAll('[data-ex]').forEach(function (inp) { S.exForm[inp.getAttribute('data-ex')] = inp.value; });
}
function allergyChips(act, selected) {
  return '<div class="row wrapx" style="gap:8px">' + ALLERGENS.map(function (a) {
    var on = selected.indexOf(a) >= 0;
    return '<button type="button" class="chip" data-act="' + act + '" data-v="' + a + '" aria-pressed="' + on + '">' + (on ? ic('check', 13) : '') + t('al_' + a) + '</button>';
  }).join('') + '</div>';
}

function renderAuth(lineBotUrl) {
  document.body.classList.add('auth-locked');
  var view = document.getElementById('view');
  var creating = false;
  var text = { error: '' };
  function paint() {
    view.innerHTML = '<div class="auth-shell"><section class="card auth-card">' +
      '<div class="auth-mark"><span class="logo" aria-hidden="true"></span></div>' +
      '<h1>' + t('auth_title') + '</h1><p class="auth-sub">' + t('auth_sub') + '</p>' +
      '<form id="auth-form" class="auth-form" autocomplete="on">' +
      '<label>' + t('auth_username') + '<input class="input" name="username" required minlength="3" maxlength="32" autocomplete="username" pattern="[A-Za-z0-9._-]+"></label>' +
      '<label>' + t('auth_password') + '<input class="input" name="password" required minlength="10" maxlength="128" type="password" autocomplete="' + (creating ? 'new-password' : 'current-password') + '"></label>' +
      '<button class="btn auth-submit" type="submit">' + (creating ? t('auth_create') : t('auth_signin')) + '</button></form>' +
      '<p class="auth-error" id="auth-error" role="status">' + esc(text.error) + '</p>' +
      '<p class="auth-switch">' + (creating ? t('auth_have') : t('auth_new')) + ' <button class="link-btn" type="button" id="auth-switch">' + (creating ? t('auth_switch_login') : t('auth_switch_create')) + '</button></p>' +
      '<div class="auth-divider"><span>' + t('auth_or') + '</span></div>' +
      '<button class="btn line-primary auth-line" id="auth-line" type="button">' + t('line_signin') + '</button>' +
      '<div class="auth-line-help" id="auth-line-help" hidden><p>' + t('auth_line_help') + '</p><div class="auth-command"><span>' + t('auth_line_command') + '</span><code>Connect GinDee</code></div>' +
      (lineBotUrl ? '<a class="btn sm ghost auth-open-line" href="' + esc(lineBotUrl) + '" target="_blank" rel="noopener noreferrer">' + t('auth_open_line') + '</a>' : '') + '</div>' +
      '<p class="auth-note">' + t('auth_password_note') + '</p>' +
      '</section></div>';
    document.getElementById('auth-switch').addEventListener('click', function () { creating = !creating; text.error = ''; paint(); });
    document.getElementById('auth-line').addEventListener('click', function () {
      var help = document.getElementById('auth-line-help'); help.hidden = !help.hidden;
    });
    document.getElementById('auth-form').addEventListener('submit', function (e) {
      e.preventDefault();
      var form = e.currentTarget, data = new FormData(form);
      var body = { username: String(data.get('username') || '').trim(), password: String(data.get('password') || '') };
      if (creating) body.device_id = DEVICE_ID;
      var submit = form.querySelector('button[type="submit"]'), error = document.getElementById('auth-error');
      submit.disabled = true; error.textContent = '';
      api(creating ? '/auth/register' : '/auth/login', { method: 'POST', body: body })
        .then(function (account) {
          S.account = account; document.body.classList.remove('auth-locked');
          return loadMe().then(route);
        }).catch(function (err) {
          var detail = err && err.detail;
          error.textContent = detail === 'username_taken' ? t('auth_error_taken') :
            detail === 'invalid_credentials' ? t('auth_error_invalid') :
            detail === 'too_many_login_attempts' ? t('auth_error_limited') :
            detail === 'password_too_short' ? t('auth_error_password') :
            detail && typeof detail === 'string' && detail.indexOf('password') >= 0 ? t('auth_error_password') : t('err_generic');
          submit.disabled = false;
        });
    });
  }
  paint();
}
function syncOnb() {
  var f = document.getElementById('profileform'); if (!f || !S.onb) return;
  ['display_name', 'nationality', 'age', 'height_cm', 'weight_kg', 'activity_level', 'goal_weight_kg', 'allergy_other'].forEach(function (k) { if (f.elements[k]) S.onb[k] = f.elements[k].value; });
}

document.addEventListener('input', function (e) {
  var el = e.target;
  if (el.hasAttribute('data-swap-metric')) {
    S.scan.swapDraft = S.scan.swapDraft || {};
    S.scan.swapDraft[el.getAttribute('data-swap-metric')] = el.value;
    return;
  }
  if (el.id === 'mealdate') { S.scan.date = el.value; return; }
  if (el.id === 'foodq') return doSearch(el.value);
  if (el.id === 'mealtext') { S.scan.draft = el.value; return; }
  if (el.id === 'planq') {
    S.pAdd.q = el.value; clearTimeout(searchTimer);
    searchTimer = setTimeout(function () {
      var q = S.pAdd.q.trim();
      (q ? api('/foods?limit=15&q=' + encodeURIComponent(q)) : Promise.resolve(null)).then(function (r) {
        S.pAdd.results = r ? r.items : null; var box = document.getElementById('planres'); if (box) box.innerHTML = planList(S.pAdd.results || S.scan.popular || []);
      }).catch(function () {});
    }, 180);
    return;
  }
  if (el.getAttribute('data-pg')) {
    S.pAdd.grams = +el.value; document.getElementById('pgv').textContent = el.value + ' g';
    document.getElementById('pgk').textContent = nf(S.pAdd.pick.per_100g.kcal * el.value / 100) + ' kcal'; return;
  }
  if (el.getAttribute('data-pt')) {
    var P = S.plan, val = +el.value, df = P.maintenance - val; S.pTarget.value = val;
    document.getElementById('ptv').textContent = nf(val);
    var pd = document.getElementById('ptd'); pd.style.color = df >= 0 ? 'var(--good)' : 'var(--mod)';
    pd.textContent = (df >= 0 ? t('deficit_day', { n: nf(df) }) : t('surplus_day', { n: nf(-df) })) + ' ' + t('vs_maint'); return;
  }
  if (el.getAttribute('data-ex')) { S.exForm[el.getAttribute('data-ex')] = el.value; updateExEstimate(); return; }
  if (el.getAttribute('data-wsl')) { S.tmpW = +el.value; document.getElementById('wval').textContent = f1(+el.value); return; }
  var sl = el.getAttribute('data-sl'); if (sl === null) return;
  var i = +sl, it = S.scan.items[i]; if (!it) return;
  if (it.base.grams) it.grams = +el.value; else it.pct = +el.value;
  var k = document.querySelector('[data-k="' + i + '"]'); if (k) k.textContent = nf(it.base.kcal * itemFactor(it)) + ' kcal';
  var p = document.querySelector('[data-p="' + i + '"]'); if (p) p.textContent = it.base.grams ? it.grams + ' g' : it.pct + '%';
  updatePlateLive();
  var preview = document.getElementById('swap-preview');
  if (preview) {
    S.scan.swapDraft = null;
    preview.innerHTML = swapPreview();
  }
});

document.addEventListener('submit', function (e) {
  var f = e.target; e.preventDefault();
  if (f.id === 'intakeform') {
    var waterCups = parseFloat(document.getElementById('water-cups').value);
    var msgMg = parseFloat(document.getElementById('msg-mg').value);
    api('/intake', { method: 'PUT', body: { water_cups: waterCups, msg_mg: isNaN(msgMg) ? 0 : msgMg } })
      .then(function (r) { S.intake = r; toast(t('saved')); render(); })
      .catch(function (err) { toast(err.status === 422 ? t('err_range') : errMsg(err), true); });
  } else if (f.id === 'supplementform') {
    var supplementName = document.getElementById('supplement-name').value.trim();
    var supplementDose = document.getElementById('supplement-dose').value.trim();
    if (!supplementName) return;
    api('/supplements', { method: 'POST', body: { name: supplementName, dose: supplementDose || null } })
      .then(function () { f.reset(); return loadIntake(); })
      .then(function () { toast(t('saved')); render(); })
      .catch(function (err) { toast(err.status === 422 ? t('err_range') : errMsg(err), true); });
  } else if (f.id === 'passwordform') {
    var currentPassword = document.getElementById('current-password').value;
    var newPassword = document.getElementById('new-password').value;
    var confirmPassword = document.getElementById('confirm-password').value;
    if (newPassword !== confirmPassword) { toast(t('password_mismatch'), true); return; }
    api('/auth/password', { method: 'POST', body: { current_password: currentPassword, new_password: newPassword } })
      .then(function () { f.reset(); toast(t('password_updated')); })
      .catch(function (err) {
        toast(err.detail === 'invalid_current_password' ? t('password_current_invalid') :
          err.status === 422 ? t('auth_error_password') : errMsg(err), true);
      });
  } else if (f.id === 'profileform') {
    syncOnb();
    var o = S.onb, first = !S.me.onboarded;
    var body = { display_name: o.display_name.trim(), sex: o.sex, age: parseInt(o.age, 10), height_cm: parseFloat(o.height_cm), weight_kg: parseFloat(o.weight_kg),
      activity_level: o.activity_level, goal: o.goal, goal_weight_kg: o.goal_weight_kg ? parseFloat(o.goal_weight_kg) : null, nationality: o.nationality || null,
      allergies: o.allergies, allergy_other: (o.allergy_other || '').trim() };
    if (!(body.age >= 18 && body.age <= 100) || !(body.height_cm >= 100 && body.height_cm <= 230) || !(body.weight_kg >= 30 && body.weight_kg <= 250) ||
        (body.goal_weight_kg != null && !(body.goal_weight_kg >= 30 && body.goal_weight_kg <= 250))) { o.err = t('err_range'); render(); return; }
    o.err = ''; S.busy = true; render();
    api('/me', { method: 'PUT', body: body }).then(function (me) {
      S.busy = false; S.me = me; S.onb = null; S.today = null; S.weights = null;
      toast(first ? t('targets_set', { n: nf(me.targets.kcal) }) : t('profile_saved'));
      if (first && S.lang) api('/prefs', { method: 'PATCH', body: { lang: S.lang } }).catch(function () {});
      go(first ? '#/today' : '#/settings');
    }).catch(function (err) { S.busy = false; o.err = err.status === 422 ? t('err_range') : errMsg(err); render(); });
  } else if (f.id === 'exform') {
    syncEx();
    var x = S.exForm, mins = parseFloat(x.minutes);
    if (!(mins > 0 && mins <= 600)) { toast(t('err_range'), true); return; }
    var when = zonedToUtc(x.date || nowParts().date, x.time || '12:00');
    if (when > new Date()) when = new Date();
    S.busy = true; renderModal();
    api('/exercise', { method: 'POST', body: { activity_type: x.type, intensity: x.intensity, duration_min: mins,
      distance_km: x.distance !== '' && DISTANCE_ACTS.indexOf(x.type) >= 0 ? parseFloat(x.distance) : null,
      kcal: x.kcal !== '' ? parseFloat(x.kcal) : null, name: x.name.trim() || null, started_at: when.toISOString() } })
      .then(function () { S.busy = false; closeModal(); toast(t('ex_saved')); return refreshAfterExercise(); })
      .catch(function (err) { S.busy = false; renderModal(); toast(err.status === 422 ? t('err_range') : errMsg(err), true); });
  } else if (f.id === 'goalform') {
    var g = parseFloat(document.getElementById('gw').value);
    if (!(g >= 30 && g <= 250)) return;
    api('/prefs', { method: 'PATCH', body: { goal_weight_kg: g } }).then(function (me) { S.me = me; return loadWeights(); })
      .then(function () { closeModal(); render(); }).catch(function (err) { toast(errMsg(err), true); });
  } else if (f.id === 'allergyform') {
    api('/prefs', { method: 'PATCH', body: { allergy_other: document.getElementById('allergyother').value } })
      .then(function (me) { S.me = me; S.fsearch = null; toast(t('allergies_saved')); render(); }).catch(function (err) { toast(errMsg(err), true); });
  } else if (f.id === 'fsform') {
    var fq = document.getElementById('fsq').value.trim();
    S.fsearch = { q: fq, cat: 'all', res: 'loading' }; render();
    api('/foodsearch', { method: 'POST', body: { query: fq, lang: S.lang } })
      .then(function (r) { S.fsearch.res = r; render(); })
      .catch(function (e) { S.fsearch.res = null; render(); toast(e && e.status === 402 ? t('fs_locked') : t('fs_failed'), true); });
  } else if (f.id === 'circleform' || f.id === 'joinform') {
    var isNew = f.id === 'circleform', val = document.getElementById(isNew ? 'cname' : 'ccode').value.trim();
    if (!val) return;
    api(isNew ? '/circle' : '/circle/join', { method: 'POST', body: isNew ? { name: val } : { code: val } })
      .then(function (r) { S.circle = r; render(true); }).catch(circleErr);
  } else if (f.id === 'proteinform') {
    var pg = parseFloat(document.getElementById('pgoal').value);
    if (!(pg >= 20 && pg <= 300)) { toast(t('err_range'), true); return; }
    api('/prefs', { method: 'PATCH', body: { protein_goal_g: pg } }).then(function (me) { S.me = me; S.today = null; return loadDay(); })
      .then(function () { toast(t('protein_saved')); render(); }).catch(function (err) { toast(errMsg(err), true); });
  } else if (f.id === 'describeform') {
    describeMeal(document.getElementById('mealtext').value);
  } else if (f.id === 'customform') {
    resetPlateTips(S.scan);
    var name = document.getElementById('cn').value.trim(), kcal = parseFloat(document.getElementById('ck').value);
    if (!name || !(kcal >= 0)) return;
    var grams = parseInt(document.getElementById('cg').value, 10) || 0;
    var newItem = { name_en: name, name_th: null, source: 'manual', grams: grams, pct: 100, allergens: [],
      base: { grams: grams, kcal: kcal, protein_g: +document.getElementById('cp').value || 0, carbs_g: +document.getElementById('cc').value || 0, fat_g: +document.getElementById('cf').value || 0 } };
    S.scan.items.push(newItem);
    api('/allergens?name=' + encodeURIComponent(name)).then(function (r) { newItem.allergens = r.allergens; if (S.scan.stage === 'review') render(); }).catch(function () {});
    S.scan.stage = 'review'; closeModal(); render(true);
  }
});

document.addEventListener('keydown', function (e) {
  if (e.key === 'Escape' && S.modal) { closeModal(); return; }
  var tg = e.target;
  if ((e.key === 'Enter' || e.key === ' ') && tg instanceof SVGElement && tg.getAttribute('data-act')) {
    e.preventDefault(); tg.dispatchEvent(new MouseEvent('click', { bubbles: true })); return;
  }
  if ((e.key === 'ArrowLeft' || e.key === 'ArrowRight') && tg instanceof SVGElement && tg.classList.contains('hit')) {
    var sib = e.key === 'ArrowLeft' ? tg.previousElementSibling : tg.nextElementSibling;
    while (sib && !(sib.classList && sib.classList.contains('hit'))) sib = e.key === 'ArrowLeft' ? sib.previousElementSibling : sib.nextElementSibling;
    if (sib) { e.preventDefault(); sib.focus(); }
    return;
  }
  if (e.key === 'Tab' && S.modal) {
    var els = document.querySelectorAll('.modal button, .modal input, .modal select, .modal a');
    if (!els.length) return;
    var first = els[0], last = els[els.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  }
});

document.addEventListener('click', function (e) {
  var accountButton = e.target.closest('[data-act="auth-signout"]');
  if (accountButton) {
    accountButton.disabled = true;
    api('/auth/logout', { method: 'POST' }).then(function () {
      location.replace(location.pathname);
    }).catch(function (err) { accountButton.disabled = false; toast(errMsg(err), true); });
    return;
  }
  var button = e.target.closest('[data-act="line-signout"]');
  if (!button) return;
  button.disabled = true;
  var isLineLogin = S.account && S.account.line_connected;
  api(isLineLogin ? '/auth/logout' : '/line/session', { method: isLineLogin ? 'POST' : 'DELETE' }).then(function () {
    location.replace(location.pathname);
  }).catch(function (err) { button.disabled = false; toast(errMsg(err), true); });
});
window.addEventListener('hashchange', function () { if (S.me) route(); });
document.addEventListener('visibilitychange', function () {
  if (!document.hidden && S.me && S.me.line_connected && !S.modal &&
      ['today', 'history', 'buddy'].indexOf(S.view) !== -1) route();
});

/* ------------------------------------------------------------------ *
 * Boot
 * ------------------------------------------------------------------ */
applyTheme();
document.getElementById('view').innerHTML = skeleton();
var lineLink = location.hash.match(/^#line-link=([A-Za-z0-9_-]{43})(&open=profile)?$/);
if (lineLink) {
  history.replaceState(null, '', location.pathname + location.search);
  var view = document.getElementById('view');
  view.innerHTML = '<div class="wrap"><section class="card pad-lg line-connect">' +
    '<span class="ic" aria-hidden="true">' + ic('link', 20) + '</span>' +
    '<h2>' + t('line_signin') + '</h2><p>' + t('line_signin_help') + '</p>' +
    '<div class="row wrapx" id="line-actions"><button type="button" class="btn line-primary" id="line-signin">' +
      ic('link', 16) + t('line_signin') + '</button><a class="link" href="/">' + t('cancel') + '</a></div>' +
    '<p role="status" id="line-status"></p><a class="link" id="line-home" href="/" hidden>GinDee</a></section></div>';
  document.getElementById('line-signin').addEventListener('click', function () {
    var button = this;
    var actions = document.getElementById('line-actions');
    var status = document.getElementById('line-status');
    actions.hidden = true;
    status.textContent = t('line_connecting');
    api('/line/session', { method: 'POST', body: { token: lineLink[1] } })
      .then(function () {
        if (lineLink[2]) history.replaceState(null, '', location.pathname + location.search + '#/profile');
        location.reload();
      })
      .catch(function (err) {
        if (err.status === 410) {
          status.textContent = t('line_link_expired');
          document.getElementById('line-home').hidden = false;
          return;
        }
        status.textContent = t('line_retry');
        actions.hidden = false;
        button.focus();
      });
  });
} else {
  api('/auth/me').then(function (account) {
    S.account = account; document.body.classList.remove('auth-locked');
    return loadMe().then(route);
  }).catch(function (err) {
    if (err.status === 401) {
      api('/auth/config').then(function (cfg) {
        if (new URLSearchParams(location.search).get('auth_error')) history.replaceState(null, '', location.pathname + location.hash);
        renderAuth(cfg.line_bot_url || '');
      }).catch(function () { renderAuth(''); });
      return;
    }
    document.getElementById('view').innerHTML = '<div class="wrap">' +
      emptyState('info', t('err_net'), '<button class="btn sm" onclick="location.reload()">Retry</button>') + '</div>';
  });
}
})();
