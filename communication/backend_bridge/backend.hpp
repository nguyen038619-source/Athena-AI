#pragma once
#include "communication/contracts/contracts.hpp"
namespace athena {
class IDataIntelligenceBackend {
  public:
    virtual ~IDataIntelligenceBackend() = default;
    virtual Response discover(const DiscoveryRequest &) = 0;
    virtual Response filter(const FilteringRequest &) = 0;
    virtual Response evaluate(const EvaluationRequest &) = 0;
    virtual Response submitFeedback(const FeedbackRequest &) = 0;
    virtual Response converse(const ConversationRequest &) = 0;
    // Reserved resource access is explicit; researchers may override it later.
    virtual Response resource(const Route &, const std::string &) = 0;
};
class UnavailableBackend final : public IDataIntelligenceBackend {
    static Response unavailable(const std::string &module) {
        return {501, error("RESEARCH_MODULE_NOT_IMPLEMENTED", "The " + module + " engine is not connected.",
                           "", module)};
    }

  public:
    Response converse(const ConversationRequest &) override {
        return unavailable("conversation");
    }
    Response discover(const DiscoveryRequest &) override {
        return unavailable("data_discovery");
    }
    Response filter(const FilteringRequest &) override {
        return unavailable("data_filtering");
    }
    Response evaluate(const EvaluationRequest &) override {
        return unavailable("data_evaluation");
    }
    Response submitFeedback(const FeedbackRequest &) override {
        return unavailable("impression");
    }
    Response resource(const Route &route, const std::string &) override {
        return unavailable(route.module);
    }
};
} // namespace athena
