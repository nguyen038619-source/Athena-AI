#pragma once
#include <RmlUi/Core.h>
#include <nlohmann/json.hpp>
#include <map>
#include <string>
#include <vector>
namespace athena {
// The animated bishop panels on the home screen. Every number comes from the recorded run or the live bridge.
class Panels {
  public:
    using Json = nlohmann::json;
    Json recorded, tasks, status;
    static std::string bishop(int size, int percent, const std::string &id = "");
    std::string frame() const;               // the terminal with its tabs
    void show(Rml::ElementDocument *document, size_t scene);
    void tick(Rml::ElementDocument *document, double seconds, bool rotate);
    void pick(Rml::ElementDocument *document, size_t scene) { picked_ = true; show(document, scene); }
    void rotate() { picked_ = false; }

  private:
    size_t scene_ = 0;
    double start_ = -1;
    bool picked_ = false;
    std::map<std::string, std::string> last_; // what is on screen, so only real changes are written
    Rml::ElementDocument *document_{};
    void put(const std::string &id, const std::string &rml);
    void style(const std::string &id, const std::string &property, const std::string &value);
    void mark(const std::string &id, const std::string &name, bool on);
    std::string overview() const, flow() const, training() const, board() const, skills() const, answers() const;
    void pellets(int path, double moving); // squares travelling along a wire; none when moving is 0
    void run_flow(double t);
    void run_training(double t);
    void run_board(double t);
    void run_skills(double t);
    void run_answers(double t);
    int solved(const char *stage) const;
    int total() const;
    std::vector<size_t> passed(const char *stage) const;
};
} // namespace athena
