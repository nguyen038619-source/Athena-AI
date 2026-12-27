#include "panels.hpp"
#include <algorithm>
#include <cmath>
#include <cstdio>
namespace athena {
namespace {
using Json = nlohmann::json;
const char *names[] = {"Overview", "Data flow", "Training", "Test board", "Skills", "Answers"};
const double lengths[] = {9, 21, 15, 12, 11, 21};
const char *stages[] = {"before_training", "athena_round_one", "athena_round_two", "plain_round_one", "plain_round_two"};
std::string num(int value) { return std::to_string(value); }
std::string commas(int value) {
    std::string text = num(value);
    for (int at = int(text.size()) - 3; at > 0; at -= 3) text.insert(size_t(at), ",");
    return text;
}
std::string decimal(double value) {
    char text[16];
    std::snprintf(text, sizeof text, "%.2f", value);
    return text;
}
std::string safe(const std::string &text) { return Rml::StringUtilities::EncodeRml(text); }
std::string word(const Json &object, const char *name) {
    auto found = object.find(name);
    return found != object.end() && found->is_string() ? found->get<std::string>() : "";
}
std::string place(int x, int y, int width = 0, int height = 0) {
    return "left:" + num(x) + "dp; top:" + num(y) + "dp;" + (width ? " width:" + num(width) + "dp;" : "") + (height ? " height:" + num(height) + "dp;" : "");
}
std::string at(int x, int y, const std::string &rml, const std::string &names = "", const std::string &id = "", int width = 0) {
    return "<div class=\"at " + names + "\"" + (id.empty() ? "" : " id=\"" + id + "\"") + " style=\"" + place(x, y, width) + "\">" + rml + "</div>";
}
std::string wire(int x, int y, int width, int height) { return "<div class=\"at wire\" style=\"" + place(x, y, width, height) + "\"/>"; }
std::string focus(const std::string &name) { return name == "balanced" ? "all four skills" : name; }
double part(double t, double from, double length) { return std::clamp((t - from) / length, 0., 1.); }
std::string cut(const std::string &text, size_t limit) { // never splits a letter
    if (text.size() <= limit) return text;
    while (limit && (static_cast<unsigned char>(text[limit]) & 0xC0) == 0x80) --limit;
    return text.substr(0, limit);
}
struct Spot { double x, y; };
// The loop: test, then teacher, then training, then back to the test.
const std::vector<Spot> paths[] = {{{114, 119}, {114, 57}, {500, 57}}, {{590, 90}, {590, 214}}, {{500, 247}, {114, 247}, {114, 185}},
    // Training: round one, its error, round two, its error.
    {{216, 44}, {488, 44}}, {{586, 126}, {586, 178}}, {{488, 260}, {216, 260}}};
Spot along(const std::vector<Spot> &path, double fraction) {
    double length = 0;
    for (size_t i = 1; i < path.size(); ++i) length += std::hypot(path[i].x - path[i - 1].x, path[i].y - path[i - 1].y);
    double left = fraction * length;
    for (size_t i = 1; i < path.size(); ++i) {
        const double piece = std::hypot(path[i].x - path[i - 1].x, path[i].y - path[i - 1].y);
        if (left <= piece) return {path[i - 1].x + (path[i].x - path[i - 1].x) * left / piece, path[i - 1].y + (path[i].y - path[i - 1].y) * left / piece};
        left -= piece;
    }
    return path.back();
}
std::string pellet_boxes() {
    std::string result;
    for (int i = 0; i < 7; ++i) result += "<div class=\"at pellet\" id=\"pellet-" + num(i) + "\"/>";
    return result;
}
// Every animated panel shares one frame: title, stage, caption, note.
std::string framed(const std::string &title, const std::string &about, const std::string &stage, const std::string &say, const std::string &note, const std::string &say_id = "") {
    return at(0, 0, title, "head") + at(0, 26, about, "dim") + "<div class=\"at stage\"><div class=\"at\" id=\"clock\"/>" + stage + "</div>" + at(0, 368, say, "say", say_id, 704) + at(0, 396, note, "dim", "", 704);
}
} // namespace

std::string Panels::bishop(int size, int percent, const std::string &id) {
    const std::string box = "width:" + num(size) + "dp; height:" + num(size) + "dp;";
    return "<div class=\"bishop\" style=\"" + box + "\"><img class=\"empty\" src=\"../images/bishop.tga\" style=\"" + box + "\"/><div class=\"full\"" + (id.empty() ? "" : " id=\"" + id + "\"") +
           " style=\"height:" + num(percent) + "%;\"><img src=\"../images/bishop.tga\" style=\"" + box + "\"/></div></div>";
}
int Panels::solved(const char *stage) const {
    return recorded.is_object() && recorded["scores"].contains(stage) ? recorded["scores"][stage].value("tasks_solved", 0) : 0;
}
int Panels::total() const { return recorded.is_object() ? std::max(1, recorded["scores"]["before_training"].value("tasks_total", 1)) : 1; }
std::vector<size_t> Panels::passed(const char *stage) const {
    std::vector<size_t> result;
    const Json &rows = tasks["stages"][stage];
    for (size_t i = 0; i < rows.size(); ++i) if (rows[i].value("passed", false)) result.push_back(i);
    return result;
}
void Panels::put(const std::string &id, const std::string &rml) {
    auto &old = last_[id];
    if (old == rml) return;
    if (auto element = document_->GetElementById(id)) { element->SetInnerRML(rml); old = rml; }
}
void Panels::style(const std::string &id, const std::string &property, const std::string &value) {
    auto &old = last_[id + "|" + property];
    if (old == value) return;
    if (auto element = document_->GetElementById(id)) { element->SetProperty(property, value); old = value; }
}
void Panels::mark(const std::string &id, const std::string &name, bool on) {
    if (auto element = document_->GetElementById(id); element && element->IsClassSet(name) != on) element->SetClass(name, on);
}
std::string Panels::frame() const {
    std::string tabs;
    for (size_t i = 0; i < std::size(names); ++i) tabs += "<button class=\"tab\" id=\"tab-" + num(int(i)) + "\" do=\"scene\" value=\"" + num(int(i)) + "\">" + names[i] + "</button>";
    return "<div id=\"terminal\"><div class=\"bar\"><div class=\"tabs\">" + tabs + "</div></div><div id=\"screen\"/></div>";
}
void Panels::show(Rml::ElementDocument *document, size_t scene) {
    document_ = document;
    auto screen = document->GetElementById("screen");
    if (!screen) return;
    scene_ = scene < std::size(names) ? scene : 0;
    start_ = -1;
    last_.clear();
    const bool ready = recorded.is_object() && tasks.is_object();
    screen->SetInnerRML(!ready || scene_ == 0 ? overview() : scene_ == 1 ? flow() : scene_ == 2 ? training() : scene_ == 3 ? board() : scene_ == 4 ? skills() : answers());
    for (size_t i = 0; i < std::size(names); ++i) mark("tab-" + num(int(i)), "on", i == scene_);
}
void Panels::tick(Rml::ElementDocument *document, double seconds, bool rotate) {
    document_ = document;
    if (!document->GetElementById("screen") || !recorded.is_object() || !tasks.is_object()) return;
    if (start_ < 0) start_ = seconds;
    double t = seconds - start_;
    if (t >= lengths[scene_]) {
        if (rotate && !picked_) { show(document, (scene_ + 1) % std::size(names)); start_ = seconds; }
        else start_ = seconds;
        t = 0;
    }
    style("clock", "width", num(int(t / lengths[scene_] * 704)) + "dp");
    if (scene_ == 1) run_flow(t);
    else if (scene_ == 2) run_training(t);
    else if (scene_ == 3) run_board(t);
    else if (scene_ == 4) run_skills(t);
    else if (scene_ == 5) run_answers(t);
}

std::string Panels::overview() const {
    std::string tiles;
    for (int row = 0; row < 3; ++row) for (int column = 0; column < 7; ++column)
        tiles += "<div class=\"at tile" + std::string((row + column) % 2 ? " odd" : "") + "\" style=\"" + place(column * 30, 334 + row * 30, 30, 30) + "\"/>";
    std::string result = "<div class=\"at pedestal\">" + tiles + at(0, 26, "ATHENA", "wordmark", "", 210) + at(20, 62, "We teach AI models what to learn next.", "tagline", "", 170) +
                         "<div class=\"at\" style=\"" + place(-18, 124, 246, 246) + "\"><img src=\"../images/bishop.tga\" style=\"width:246dp; height:246dp;\"/></div></div>";
    const int left = 238;
    if (recorded.is_object()) {
        result += at(left, 0, num(solved(stages[2])) + " of " + num(total()), "hero") + at(left + 150, 8, "test tasks solved after two rounds,<br/>up from " + num(solved(stages[0])) + " before training.", "beside");
        int y = 62;
        for (auto key : {"before_training", "athena_round_one", "plain_round_one", "athena_round_two", "plain_round_two"}) {
            std::string name = key;
            std::replace(name.begin(), name.end(), '_', ' ');
            const std::string look = key[0] == 'a' ? "" : key[0] == 'p' ? " plain" : "";
            result += at(left, y, name, look == " plain" ? "dim" : "") + "<div class=\"at rail\" style=\"" + place(left + 140, y + 3, 270, 11) + "\"><div class=\"amount" + look + "\" style=\"width:" + num(solved(key) * 100 / total()) + "%;\"/></div>" +
                      at(left + 424, y, num(solved(key)) + "/" + num(total()), look == " plain" ? "dim" : "");
            y += 20;
        }
    }
    auto box = [&](int x, int y, int width, const char *name, bool used) { return at(left + x, 188 + y, name, used ? "box" : "box idle", "", width); };
    auto thread = [&](int x, int y, int width, int height) { return wire(left + x, 188 + y, width, height); };
    auto tip = [&](int x, int y, const char *mark) { return at(left + x, 188 + y, mark); };
    result += "<div class=\"at rule\" style=\"" + place(left, 174, 466, 1) + "\"/>";
    result += box(0, 4, 118, "GitHub crawler", false) + box(150, 4, 82, "Evaluate", true) + box(264, 4, 78, "Lessons", true) + box(374, 4, 92, "Fine-tune", true);
    for (int x : {123, 237, 347}) result += thread(x, 17, 21, 1) + tip(x + 16, 8, "&gt;");
    result += box(0, 56, 118, "Hardware Palace", false) + box(264, 56, 92, "Impression", false);
    result += thread(420, 30, 1, 39) + thread(364, 69, 57, 1) + tip(361, 60, "&lt;") + thread(191, 69, 68, 1) + thread(191, 36, 1, 34) + tip(188, 32, "^");
    result += "<div class=\"at key\" style=\"" + place(left, 287) + "\"/>" + at(left + 14, 282, "used in our recorded run", "dim") + "<div class=\"at key idle\" style=\"" + place(left + 200, 287) + "\"/>" + at(left + 214, 282, "built, not used in this run", "dim");
    result += "<div class=\"at rule\" style=\"" + place(left, 312, 466, 1) + "\"/>";
    if (status.is_object()) {
        const std::string teacher = word(status, "teacher"), student = word(status, "student");
        const bool ready = !teacher.empty() && !student.empty(), busy = !word(status, "active_run").empty();
        const std::pair<const char *, std::string> facts[] = {{"Teacher", teacher.empty() ? "not connected" : "connected"}, {"Student", student.empty() ? "not connected" : "connected"},
            {"Training", busy ? "running now" : ready ? "waits for your OK" : "needs models"}, {"API key", "not needed"}};
        int x = left;
        for (auto &[name, value] : facts) {
            const bool good = value == "connected" || value == "not needed" || (name[1] == 'r' && ready);
            result += at(x, 324, name, "dim") + at(x, 343, value, good ? "good" : "wait");
            x += 120;
        }
    }
    if (recorded.is_object()) result += "<div class=\"at rule\" style=\"" + place(left, 374, 466, 1) + "\"/>" + at(left, 386, safe(word(recorded, "limits")), "dim", "", 466);
    return result;
}

std::string Panels::flow() const {
    std::string stage = wire(114, 57, 386, 1) + wire(114, 57, 1, 62) + wire(590, 90, 1, 124) + wire(114, 247, 386, 1) + wire(114, 185, 1, 62);
    auto node = [](int x, int y, const char *id, const char *name) {
        return "<div class=\"at node\" id=\"node-" + std::string(id) + "\" style=\"" + place(x, y, 180, 66) + "\"><div class=\"name\">" + name + "</div><div id=\"value-" + id + "\"/></div>";
    };
    stage += node(24, 119, "0", "Test the student") + node(500, 24, "1", "Teacher picks a lesson") + node(500, 214, "2", "Student trains");
    stage += "<div class=\"at\" style=\"" + place(264, 64, 176, 176) + "\">" + bishop(176, 0, "flow-fill") + "</div>";
    stage += pellet_boxes();
    return framed("How a lesson travels", "Test, pick a lesson, train, and test again", stage, "", "The bishop fills up as the student solves more of its " + num(total()) + " test tasks.", "flow-say");
}
void Panels::pellets(int path, double moving) {
    for (int i = 0; i < 7; ++i) {
        const double fraction = moving * 1.5 - i * .08;
        const bool seen = moving > 0 && fraction > 0 && fraction < 1;
        style("pellet-" + num(i), "visibility", seen ? "visible" : "hidden");
        if (!seen) continue;
        const Spot spot = along(paths[path], fraction);
        style("pellet-" + num(i), "left", num(int(spot.x) - 4) + "dp");
        style("pellet-" + num(i), "top", num(int(spot.y) - 4) + "dp");
    }
}
void Panels::run_flow(double t) {
    const Json &rounds = recorded["training"];
    if (!rounds.is_array() || rounds.size() < 2) return;
    const int before = solved(stages[0]), one = solved(stages[1]), two = solved(stages[2]);
    const std::string of = " of " + num(total()), first = focus(word(rounds[0], "focus")), second = focus(word(rounds[1], "focus"));
    const std::string steps = num(rounds[0].value("steps", 0)), more = num(rounds[1].value("steps", 0)), values = commas(rounds[0].value("values", 0)), all = commas(rounds[1].value("values", 0));
    const std::string say[] = {"First, a test. The student solves " + num(before) + of + " tasks.", "The teacher reads its practice scores and picks " + first + ".",
                               "The student trains for " + steps + " steps. Only " + values + " new values change.", "Tested again: " + num(one) + of + ".",
                               "The teacher picks again, this time " + second + ".", more + " more steps, now " + all + " new values in all.", "Final test: " + num(two) + of + " solved."};
    const double stay = 1.7, travel = 1.1;
    const int stop = std::min(6, int(t / (stay + travel)));
    const double moving = stop == 6 ? 0 : part(t - stop * (stay + travel), stay, travel);
    const int node = stop % 3;
    for (int i = 0; i < 3; ++i) mark("node-" + num(i), "on", i == node && moving == 0);
    put("flow-say", say[stop]);
    const int now = stop >= 6 ? two : stop >= 3 ? one : before;
    put("value-0", num(now) + of + " solved");
    put("value-1", stop >= 4 ? second : stop >= 1 ? first : "waiting");
    put("value-2", stop >= 5 ? all + " values" : stop >= 2 ? values + " values" : "waiting");
    style("flow-fill", "height", num(now ? 4 + 92 * now / total() : 0) + "%"); // The picture has a small margin.
    pellets(node, moving);
}

std::string Panels::training() const {
    std::string stage = wire(216, 44, 272, 1) + wire(586, 126, 1, 52) + wire(216, 260, 272, 1);
    stage += "<div class=\"at building\" style=\"" + place(262, 62, 180, 180) + "\">" + bishop(180, 0, "build-fill") + "</div>";
    const Json &rounds = recorded["training"];
    // Clockwise like the data flow: round one, its error, round two, its error.
    const Spot steps[] = {{20, 20}, {488, 178}}, errors[] = {{488, 20}, {20, 178}};
    const char *title[] = {"Round one", "Round two"};
    for (int i = 0; i < 2 && rounds.is_array() && i < int(rounds.size()); ++i) {
        auto card = [&](Spot spot, int id, const std::string &name) {
            return "<div class=\"at node card-node\" id=\"part-" + num(id) + "\" style=\"" + place(int(spot.x), int(spot.y), 196, 106) + "\"><div class=\"name\">" + name + "</div>";
        };
        stage += card(steps[i], i * 2, title[i] + std::string(": ") + safe(focus(word(rounds[size_t(i)], "focus")))) + at(12, 34, "steps") + at(12, 34, "", "right", "count-" + num(i), 170) +
                 "<div class=\"at track\" style=\"" + place(12, 57, 170, 11) + "\"><div class=\"step-bar\" id=\"steps-" + num(i) + "\"/></div>" + at(12, 76, "", "", "note-" + num(i), 180) + "</div>";
        stage += card(errors[i], i * 2 + 1, title[i] + std::string(" error"));
        for (int j = 0; j < 2; ++j)
            stage += at(12, 38 + j * 28, j ? "at end" : "at start") + "<div class=\"at track\" style=\"" + place(74, 41 + j * 28, 72, 11) + "\"><div class=\"error-bar\" id=\"error-" + num(i * 2 + j) + "\"/></div>" + at(12, 38 + j * 28, "", "right", "loss-" + num(i * 2 + j), 170);
        stage += "</div>";
    }
    return framed("The student being trained", "The recorded run, replayed faster", stage + pellet_boxes(), "The bishop is built row by row as the steps go by. The original model file stays frozen.",
                  "Error is the average over the first and last 20 steps of each round. Shorter is better.");
}
void Panels::run_training(double t) {
    const Json &rounds = recorded["training"];
    if (!rounds.is_array() || rounds.size() < 2) return;
    const double done[] = {part(t, .6, 4), part(t, 7.6, 4)}, ended[] = {5.5, 12.5};
    const int now = t < 4.6 ? 0 : t < 5.5 ? -1 : t < 6.7 ? 1 : t < 7.6 ? -2 : t < 11.6 ? 2 : t < 12.5 ? -3 : 3; // below zero: on a wire
    for (int i = 0; i < 4; ++i) mark("part-" + num(i), "on", i == now);
    const double left[] = {0, 4.6, 6.7, 11.6};
    pellets(now < 0 ? 2 - now : 3, now < 0 ? part(t, left[-now], .9) : 0);
    const double worst = std::max(.01, rounds[0].value("loss_start", 1.));
    // One pixel row at a time: rows 2 to 61 of the 64 in the picture.
    const int rows = int(60 * (done[0] + done[1]) / 2);
    style("build-fill", "height", rows ? std::to_string((rows + 2) * 100. / 64) + "%" : "0%");
    for (int i = 0; i < 2; ++i) {
        const Json &round = rounds[size_t(i)];
        const int steps = round.value("steps", 0);
        style("steps-" + num(i), "width", num(int(done[i] * 100)) + "%");
        put("count-" + num(i), num(int(done[i] * steps)) + "/" + num(steps));
        const double losses[] = {round.value("loss_start", 0.), round.value("loss_end", 0.)};
        const bool seen[] = {done[i] * steps >= 20, t >= ended[i]};
        for (int j = 0; j < 2; ++j) {
            style("error-" + num(i * 2 + j), "width", seen[j] ? num(int(losses[j] / worst * 100)) + "%" : "0%");
            put("loss-" + num(i * 2 + j), seen[j] ? decimal(losses[j]) : "");
        }
        put("note-" + num(i), done[i] >= 1 ? commas(round.value("values", 0)) + " new values" : "");
    }
}

std::string Panels::board() const {
    std::string stage;
    const Json &rows = tasks["stages"][stages[0]];
    for (size_t i = 0; i < rows.size() && i < 12; ++i) {
        const int column = int(i % 4), row = int(i / 4);
        stage += "<div class=\"at square" + std::string((column + row) % 2 ? " odd" : "") + "\" style=\"" + place(column * 110, 2 + row * 101, 110, 101) + "\"><div class=\"tide\" id=\"tide-" + num(int(i)) +
                 "\"/><div class=\"task\">" + safe(word(rows[i], "task")) + "</div></div>";
    }
    stage += "<div class=\"at\" id=\"hopper\" style=\"" + place(540, 176) + "\"><img src=\"../images/bishop.tga\" style=\"width:64dp; height:64dp;\"/></div>";
    stage += at(470, 40, "", "strong", "board-round", 210) + at(470, 62, "", "big", "board-score", 210) + at(470, 118, "tasks solved", "dim");
    return framed("Test board", "One square for each test task", stage, "Green shows how many of the " + commas(tasks.value("checks_per_task", 0)) + " checks an answer passes. The bishop visits solved tasks.",
                  "Both rounds were tested on the same 12 tasks, so treat this as a small trial.");
}
void Panels::run_board(double t) {
    const char *titles[] = {"Before training", "After round one", "After round two"};
    const int round = t < 2.5 ? 0 : t < 6 ? 1 : 2;
    const double since = t - (round == 0 ? 0 : round == 1 ? 2.5 : 6);
    const Json &rows = tasks["stages"][stages[round]];
    const double checks = std::max(1, tasks.value("checks_per_task", 1));
    for (size_t i = 0; i < rows.size() && i < 12; ++i) {
        const double share = rows[i].value("correct", 0) / checks;
        style("tide-" + num(int(i)), "height", num(share > 0 ? std::max(2, int(share * 100)) : 0) + "%");
    }
    put("board-round", titles[round]);
    put("board-score", num(solved(stages[round])) + "/" + num(total()));
    const auto spots = passed(stages[round]);
    int x = 540, y = 176;
    if (!spots.empty() && since > .5) {
        const size_t spot = spots[size_t((since - .5) / 1.1) % spots.size()];
        x = int(spot % 4) * 110 + 24;
        y = 2 + int(spot / 4) * 101 + 36;
    }
    style("hopper", "left", num(x) + "dp");
    style("hopper", "top", num(y) + "dp");
}

std::string Panels::skills() const {
    const char *heads[] = {"before", "ATHENA 1", "ATHENA 2", "plain 1", "plain 2"};
    std::string stage = "<div class=\"at spotlight\" style=\"" + place(360, 14, 106, 276) + "\"/>";
    for (int column = 0; column < 5; ++column) stage += at(154 + column * 108, 26, heads[column], column == 2 ? "good" : column > 2 ? "dim" : "");
    int row = 0;
    for (auto &[name, base] : recorded["scores"][stages[0]]["skills"].items()) {
        const int y = 66 + row++ * 56;
        stage += at(24, y + 4, safe(name), "strong");
        for (int column = 0; column < 5; ++column) {
            const Json &score = recorded["scores"][stages[column]]["skills"][name];
            std::string pips;
            for (int i = 0; i < score[1].get<int>(); ++i) pips += "<div class=\"pip" + std::string(i < score[0].get<int>() ? " won" : "") + (column > 2 ? " plain" : "") + "\"/>";
            stage += at(154 + column * 108, y, pips, "pips", "pips-" + num(row) + "-" + num(column));
        }
    }
    // Say plainly what the second round gained and lost.
    std::string gained, lost;
    for (auto &[name, score] : recorded["scores"][stages[1]]["skills"].items()) {
        const int change = recorded["scores"][stages[2]]["skills"][name][0].get<int>() - score[0].get<int>();
        if (change > 0) gained += (gained.empty() ? "" : " and ") + name;
        if (change < 0) lost += (lost.empty() ? "" : " and ") + name;
    }
    return framed("What it can do", "Each square is one test task, filled if solved", stage, "Round two gained " + safe(gained.empty() ? "nothing" : gained) + (lost.empty() ? "." : ", and forgot " + safe(lost) + "."), safe(word(recorded, "limits")));
}
void Panels::run_skills(double t) {
    for (int row = 1; row <= 6; ++row) for (int column = 0; column < 5; ++column) mark("pips-" + num(row) + "-" + num(column), "seen", t > .3 + column * .9 + row * .1);
}

std::string Panels::answers() const {
    std::string stage = at(20, 16, "", "strong", "answer-task", 660);
    stage += "<div class=\"at sheet\" style=\"" + place(20, 46, 322, 238) + "\">" + at(14, 10, "Before training", "dim") + at(14, 34, "", "old", "answer-old", 294) + "</div>";
    stage += "<div class=\"at sheet after\" style=\"" + place(362, 46, 322, 238) + "\">" + at(14, 10, "After round two", "good") + at(14, 38, "", "new-answer", "answer-new", 294) +
             "<div class=\"at\" style=\"" + place(196, 116, 118, 118) + "\">" + bishop(118, 0, "answer-fill") + "</div>" + at(14, 176, "", "", "answer-check", 180) + "</div>";
    return framed("Same question, before and after", "Real saved answers, long ones cut short", stage, "These are tasks it learned to solve. It still fails others, as the test board shows.", "Answers come from the recorded run.");
}
void Panels::run_answers(double t) {
    const auto spots = passed(stages[2]);
    if (spots.empty()) return;
    const double each = lengths[5] / double(std::min<size_t>(4, spots.size()));
    const size_t which = std::min(spots.size() - 1, size_t(t / each));
    const double now = t - double(which) * each;
    const Json &old = tasks["stages"][stages[0]][spots[which]], &fresh = tasks["stages"][stages[2]][spots[which]];
    std::string before = word(old, "answer"), after = word(fresh, "answer");
    int lines = 0;
    for (size_t i = 0; i < before.size(); ++i) if (before[i] == '\n' && ++lines == 9) before.resize(i);
    const bool shortened = before.size() < word(old, "answer").size() || before.size() > 300;
    before = cut(before, 300) + (shortened ? " \u2026" : "");
    const double typed = part(now, 1.4, 1.9);
    put("answer-task", "Task: " + safe(word(fresh, "task")));
    put("answer-old", safe(before));
    put("answer-new", "&gt; " + safe(cut(after, size_t(double(after.size()) * typed))) + (typed < 1 ? "\u2588" : ""));
    const int checks = tasks.value("checks_per_task", 0);
    put("answer-check", now > 3.5 ? commas(fresh.value("correct", 0)) + " of " + commas(checks) + " checks pass.<br/>It was " + commas(old.value("correct", 0)) + " before." : "");
    style("answer-fill", "height", num(int(typed * 100)) + "%");
}
} // namespace athena
